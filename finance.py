"""Read-only ledger calculations with journal and source-page evidence."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
ROLES = {"asset", "liability", "equity", "revenue", "expense"}
QUESTIONS = {
    "profit": "profit", "what was profit?": "profit", "what is our profit?": "profit",
    "revenue": "revenue", "what was revenue?": "revenue", "expenses": "expenses",
    "what were expenses?": "expenses",
}


def cents(text: str) -> int:
    """Parse a nonnegative dollar amount without rounding or binary floats."""
    if not isinstance(text, str) or not re.fullmatch(r"\d{1,12}(?:\.\d{1,2})?", text):
        raise ValueError("Amounts must be nonnegative decimal strings with at most two decimal places.")
    whole, _, fraction = text.partition(".")
    return int(whole) * 100 + int(fraction.ljust(2, "0") or "0")


def money(value: int) -> str:
    sign = "-" if value < 0 else ""
    whole, remainder = divmod(abs(value), 100)
    return f"{sign}{whole:,}.{remainder:02d}"


def iso_day(value: str) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Dates must use YYYY-MM-DD.")
    return date.fromisoformat(value)


@dataclass(frozen=True)
class Line:
    entry_id: str
    day: date
    account: str
    role: str
    debit: int
    credit: int
    document: str
    page: int

    def evidence(self) -> dict:
        return {"entry_id": self.entry_id, "date": self.day.isoformat(), "account": self.account,
                "role": self.role, "debit": money(self.debit), "credit": money(self.credit),
                "document": self.document, "page": self.page,
                "source_url": f"/documents/{self.document}/{self.page}"}


class Ledger:
    def __init__(self, ledger_path: Path = ROOT / "data" / "ledger.csv",
                 pages_path: Path = ROOT / "data" / "pages.json") -> None:
        self.pages = json.loads(pages_path.read_text(encoding="utf-8"))
        if not isinstance(self.pages, dict):
            raise ValueError("Document pages must be an object.")
        for document, pages in self.pages.items():
            if not re.fullmatch(r"[A-Za-z0-9-]+", document) or not isinstance(pages, dict):
                raise ValueError("Each document must map a simple document ID to its pages.")
            for page, text in pages.items():
                if (not re.fullmatch(r"[1-9]\d{0,3}", page)
                        or not isinstance(text, str) or not text.strip()):
                    raise ValueError("Document pages need positive page numbers and nonempty text.")
        self.lines: list[Line] = []
        journals: dict[str, list[Line]] = {}
        seen: set[tuple] = set()
        accounts: dict[str, str] = {}
        with ledger_path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            expected = ["entry_id", "date", "account", "role", "debit", "credit", "document", "page"]
            if reader.fieldnames != expected:
                raise ValueError("Ledger CSV has an unexpected column layout.")
            for row in reader:
                if None in row or any(value is None for value in row.values()):
                    raise ValueError("Ledger CSV row has missing or extra columns.")
                if not re.fullmatch(r"[A-Za-z0-9-]+", row["entry_id"]):
                    raise ValueError("Each journal needs a valid entry ID.")
                if not row["account"].strip() or row["role"] not in ROLES:
                    raise ValueError("Account name or role is invalid.")
                if row["account"] in accounts and accounts[row["account"]] != row["role"]:
                    raise ValueError("An account cannot change its accounting role.")
                accounts[row["account"]] = row["role"]
                if not re.fullmatch(r"[A-Za-z0-9-]+", row["document"]):
                    raise ValueError("Document IDs must be simple names.")
                if not re.fullmatch(r"[1-9]\d{0,3}", row["page"]):
                    raise ValueError("Source pages must be positive page numbers.")
                page = int(row["page"])
                source = self.pages.get(row["document"], {}).get(str(page))
                if not isinstance(source, str) or not source.strip():
                    raise ValueError("Every ledger line needs an existing source page.")
                debit, credit = cents(row["debit"]), cents(row["credit"])
                if (debit == 0) == (credit == 0):
                    raise ValueError("Each line must have exactly one nonzero debit or credit.")
                line = Line(row["entry_id"], iso_day(row["date"]), row["account"], row["role"],
                            debit, credit, row["document"], page)
                identity = tuple(row.values())
                if identity in seen:
                    raise ValueError("Duplicate ledger row.")
                seen.add(identity)
                self.lines.append(line)
                journals.setdefault(line.entry_id, []).append(line)
        if not self.lines:
            raise ValueError("Ledger is empty.")
        for entry_id, rows in journals.items():
            if sum(row.debit - row.credit for row in rows) != 0:
                raise ValueError(f"Unbalanced journal: {entry_id}.")
            if len({row.day for row in rows}) != 1:
                raise ValueError(f"Journal dates disagree: {entry_id}.")
        self.first = min(row.day for row in self.lines)
        self.last = max(row.day for row in self.lines)

    def answer(self, question: str = "profit", start: str | None = None,
               end: str | None = None) -> dict:
        """Use a fixed question allowlist; arbitrary model or user code never runs."""
        metric = QUESTIONS.get(question.strip().lower()) if isinstance(question, str) else None
        if metric is None:
            raise ValueError("Ask profit, revenue, or expenses. Other questions are unsupported.")
        begin, finish = iso_day(start) if start else self.first, iso_day(end) if end else self.last
        if begin > finish:
            raise ValueError("Start date must be on or before end date.")
        rows = [row for row in self.lines if begin <= row.day <= finish]
        if not rows:
            raise ValueError("No ledger entries exist in that period; no figure is available.")
        revenue = sum(row.credit - row.debit for row in rows if row.role == "revenue")
        expenses = sum(row.debit - row.credit for row in rows if row.role == "expense")
        result = {"revenue": revenue, "expenses": expenses, "profit": revenue - expenses}[metric]
        roles = {"revenue", "expense"} if metric == "profit" else {"revenue" if metric == "revenue" else "expense"}
        contributing = [row for row in rows if row.role in roles]
        ids = {row.entry_id for row in contributing}
        return {"metric": metric, "currency": "USD", "amount": money(result), "amount_cents": result,
                "start": begin.isoformat(), "end": finish.isoformat(),
                "totals": {"revenue": money(revenue), "expenses": money(expenses), "profit": money(revenue - expenses)},
                "formula": {"profit": "revenue - expenses", "revenue": "sum(revenue credits - debits)",
                            "expenses": "sum(expense debits - credits)"}[metric],
                "evidence": [row.evidence() for row in contributing],
                "journals": [row.evidence() for row in rows if row.entry_id in ids]}

    def document_page(self, document: str, page: int) -> str:
        try:
            return self.pages[document][str(page)]
        except KeyError as exc:
            raise ValueError("Source page not found.") from exc


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="?", default="profit")
    parser.add_argument("--start")
    parser.add_argument("--end")
    args = parser.parse_args()
    try:
        print(json.dumps(Ledger().answer(args.question, args.start, args.end), indent=2))
    except (ValueError, OSError) as exc:
        parser.exit(2, f"Error: {exc}\n")
