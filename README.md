# Ledger evidence workspace

Calculate revenue, expenses and profit from balanced journals, then follow each result to the ledger lines and document pages behind it. The sample contains invented USD books for Northbank Studio. Arithmetic uses integer cents so decimal inputs never pass through binary floating-point calculations.

The November example reports revenue of **USD 19,300.30**, expenses of **USD 9,850.30**, and profit of **USD 9,450.00**. A customer refund reduces revenue. December has separate entries, so changing the date range changes both the answer and its evidence.

## Run

Python 3.11 or newer; no packages or keys are required.

```powershell
python -B app.py
```

Open <http://127.0.0.1:8905/>. The process stays in the foreground until Ctrl+C. It binds only to loopback and offers read-only GET routes. Use `--port 8915` to select another port.

```powershell
python -B finance.py profit --start 2026-11-01 --end 2026-11-30
python -B finance.py revenue --start 2026-12-01 --end 2026-12-31
python -B -m unittest discover -s tests -v
```

The CLI prints JSON with exact cents, formatted totals, contributing ledger lines and complete balanced journals. The same result is available at `/api/answer?q=profit&start=2026-11-01&end=2026-11-30`. Source-page links open `/documents/INV-102/2`, for example. `/health` reports readiness.

## How evidence stays attached

```mermaid
flowchart LR
    CSV[Balanced journal CSV] --> Validate[Validate amounts, dates, roles and sources]
    Pages[Document page text fixtures] --> Validate
    Validate --> Ledger[Read-only ledger]
    Question[Allowed question and date range] --> Calculate[Integer-cent calculation]
    Ledger --> Calculate
    Calculate --> Answer[Result and contributing lines]
    Answer --> Journals[Complete balanced journals]
    Answer --> Citation[Document ID and page citation]
    Citation --> Pages
```

Journal debits must equal credits, and every line must reference an existing text page. Each account keeps one accounting role. Revenue is credits minus debits on revenue accounts; expenses are debits minus credits on expense accounts; profit is revenue minus expenses. Asset, liability and equity lines do not enter profit. Full journals remain available to inspect the counterpart lines.

Both date boundaries are inclusive. A period with no ledger entries produces an explicit unavailable response. A period with entries but no contributing accounts has a zero result and an empty contribution list. Dates outside the sample's overall span are accepted only if the selected period contains entries. The response always states the requested bounds; it does not infer missing accruals or certify period completeness.

## CODE MAP

| File | Responsibility and connection |
|---|---|
| `finance.py` | Validates the CSV and source references, parses exact cents and ISO dates, calculates the allowlisted metrics, and supplies evidence to both the CLI and HTTP app. |
| `app.py` | Serves the responsive form, result tables, full journals, source pages, JSON API and health route using `finance.Ledger`. All HTML is escaped and rendered on the server. |
| `data/ledger.csv` | Six November and two December synthetic balanced journals; each line records its accounting role and source-page reference. |
| `data/pages.json` | Invented document text indexed by document ID and page number; the target of every evidence link. |
| `tests/test_finance.py` | Checks exact totals, refunds, period isolation, citation resolution, malformed ledgers, restricted questions and read-only HTTP contracts. |
| `requirements.txt` | Documents the standard-library-only runtime. |
| `.gitignore` | Excludes caches, environments, local secrets and generated database/artifact files. |
| `README.md` | Explains the calculations, architecture, run commands and scope. |

## Scope and upstream

This is an independent, bounded demonstration of deterministic finance answers with source drill-downs. It is inspired by the open-source [OfinTech Desk](https://github.com/OfinTech/ofinTech-Desk) workspace. Reference inspected: revision `505822604c9bedfb8dc1ce52b3f0468e0af1ca5e` (2026-12-09), including its README and deterministic finance/analysis tool modules. No upstream code is copied.

The question router supports `profit`, `revenue`, `expenses` and a few exact English aliases, not unrestricted natural-language finance questions. It never evaluates user code or SQL. The included books are examples, not a complete accounting system or advice.

Source pages here are supplied text fixtures. Scanned-document ingestion, OCR and multilingual extraction are not implemented or claimed. The upstream application's desktop UI, model providers, Excel/Word editing, accounting connectors, team permissions and model-generated answers are outside this small project's scope. No email or other external delivery exists in this app. No external services or production records are accessed.
