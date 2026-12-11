"""Calculation, source-integrity and read-only HTTP contract checks."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen

from app import make_handler
from finance import ROOT, Ledger, cents, iso_day, money


class CalculationTests(unittest.TestCase):
    def setUp(self):
        self.ledger = Ledger()

    def test_november_exact_profit_and_refund(self):
        result = self.ledger.answer("profit", "2026-11-01", "2026-11-30")
        self.assertEqual(result["amount_cents"], 945000)
        self.assertEqual(result["totals"], {"revenue": "19,300.30", "expenses": "9,850.30", "profit": "9,450.00"})
        self.assertEqual(len(result["evidence"]), 6)
        self.assertEqual(len(result["journals"]), 12)

    def test_december_does_not_mix_periods(self):
        result = self.ledger.answer("profit", "2026-12-01", "2026-12-31")
        self.assertEqual(result["amount_cents"], 70000)
        self.assertEqual({row["entry_id"] for row in result["evidence"]}, {"J007", "J008"})

    def test_inclusive_boundaries(self):
        self.assertEqual(self.ledger.answer("revenue", "2026-11-08", "2026-11-08")["amount_cents"], 780020)

    def test_metric_only_cites_contributing_journals(self):
        result = self.ledger.answer("revenue", "2026-11-01", "2026-11-30")
        self.assertEqual({line["role"] for line in result["evidence"]}, {"revenue"})
        self.assertEqual({line["entry_id"] for line in result["journals"]}, {"J001", "J002", "J003"})

    def test_every_citation_resolves(self):
        for row in self.ledger.answer()["evidence"]:
            self.assertIn(row["document"], self.ledger.document_page(row["document"], row["page"]))
        self.assertEqual(self.ledger.answer("revenue", "2026-11-08", "2026-11-08")["evidence"][0]["page"], 2)

    def test_money_parser_rejects_unsafe_values(self):
        for value in ["NaN", "Infinity", "1e6", "-2", "1.001", " 2", "", None, 1.2, "1,000", "9999999999999"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                cents(value)

    def test_exact_cents_and_negative_format(self):
        self.assertEqual(cents("0.1") + cents("0.20"), 30)
        self.assertEqual(money(-120030), "-1,200.30")

    def test_unknown_query_and_empty_period_rejected(self):
        for question, start, end in [("profit; DROP TABLE ledger", None, None), ("balance sheet", None, None),
                                     ("profit", "2027-01-01", "2027-01-31"), ("profit", "2026-12-01", "2026-11-01")]:
            with self.subTest(question=question, start=start), self.assertRaises(ValueError):
                self.ledger.answer(question, start, end)

    def test_dates_are_strict(self):
        for value in ["20261101", "2026-1-01", "2026-02-30", "not a date"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                iso_day(value)

    def test_missing_page_rejected(self):
        with self.assertRaises(ValueError):
            self.ledger.document_page("INV-102", 3)

    def test_malformed_page_schema_rejected(self):
        for pages in [[], {"INV-101": []}, {"INV-101": "text"}, {"INV-101": {"0": "text"}},
                      {"INV-101": {"1": []}}, {"INV-101": {"1": " "}}, {"../bad": {"1": "text"}}]:
            with self.subTest(pages=pages), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "pages.json"
                path.write_text(json.dumps(pages), encoding="utf-8")
                with self.assertRaises(ValueError):
                    Ledger(ROOT / "data/ledger.csv", path)

    def test_corrupt_ledger_rejected(self):
        with (ROOT / "data/ledger.csv").open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        mutations = {
            "unbalanced": lambda r: r[0].update(debit="12000.11"),
            "unknown role": lambda r: r[0].update(role="mystery"),
            "missing citation": lambda r: r[0].update(page="3"),
            "nonfinite": lambda r: r[0].update(debit="NaN"),
            "same entry different date": lambda r: r[0].update(date="2026-11-03"),
            "role conflict": lambda r: r[0].update(role="revenue"),
            "zero line": lambda r: r[0].update(debit="0"),
            "double side": lambda r: r[0].update(credit="1"),
            "duplicate": lambda r: r.append(dict(r[0])),
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                changed = [dict(row) for row in rows]
                mutate(changed)
                path = Path(directory) / "ledger.csv"
                with path.open("w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(changed)
                with self.assertRaises(ValueError):
                    Ledger(path, ROOT / "data/pages.json")


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(Ledger()))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def test_preview_and_source_pages(self):
        for path in ["/", "/?q=revenue&start=2026-11-01&end=2026-11-30", "/?q=expenses", "/documents/INV-102/2", "/health"]:
            with self.subTest(path=path), urlopen(self.base + path) as response:
                self.assertEqual(response.status, 200)
                self.assertTrue(response.read())

    def test_json_exact_result(self):
        with urlopen(self.base + "/api/answer?q=profit&start=2026-11-01&end=2026-11-30") as response:
            result = json.load(response)
        self.assertEqual(result["amount_cents"], 945000)

    def test_invalid_or_ambiguous_request(self):
        for path in ["/api/answer?q=unknown", "/api/answer?q=profit&q=revenue", "/?other=value", "/?start=bad"]:
            with self.subTest(path=path), self.assertRaises(HTTPError) as error:
                urlopen(self.base + path)
            self.assertEqual(error.exception.code, 400)

    def test_unknown_page_not_found(self):
        for path in ["/documents/INV-102/3", "/documents/../1", "/missing"]:
            with self.subTest(path=path), self.assertRaises(HTTPError) as error:
                urlopen(self.base + path)
            self.assertEqual(error.exception.code, 404)

    def test_post_method_unavailable(self):
        from urllib.request import Request
        with self.assertRaises(HTTPError) as error:
            urlopen(Request(self.base + "/api/answer", data=b"{}", method="POST"))
        self.assertEqual(error.exception.code, 501)


if __name__ == "__main__":
    unittest.main()
