# Invoice Processing

[![CI](https://github.com/serdev43-ai/invoice-processing/actions/workflows/ci.yml/badge.svg)](https://github.com/serdev43-ai/invoice-processing/actions/workflows/ci.yml)

[Українською](README.uk.md)

Upload an invoice as a PDF or a phone photo, or forward it by email. The service reads it, extracts the supplier, number, date, amounts, VAT and rows, checks the arithmetic, and asks a person only where something is doubtful. Approved data goes to PostgreSQL, CSV and Google Sheets.

**[Live demo](https://serdev43-ai.github.io/invoice-processing/)**: in your browser, no installation. 20 invented documents were read in advance by the free mode; checks, corrections, approval and export work on the page. Your own files need the full version.

![Review screen: the document on the left, extracted fields on the right](docs/screenshots/review.jpg)

## The problem

An accountant retypes every invoice by hand: supplier, number, date, amounts, each row. It is slow, and a swapped digit is noticed only when the payment does not match.

| | Before | After |
|---|---|---|
| Entering one invoice | about 5 min of typing | about 1 min of checking |
| Mistakes in sums | noticed later, or never | found before approval |
| Same invoice sent twice | noticed by memory | reported automatically |
| Who changed what | unknown | history of every document |

**The times are an estimate, not a measurement.** With 100 invoices a month: 100 × (5 − 1) min ≈ 6.7 hours a month. Replace the numbers with your own.

## Run it

Only Docker is needed. No keys, no accounts, no cost.

```bash
docker compose up
```

Open <http://localhost:8089> and log in with `accountant@example.test` / `demo-password`. Twelve demo documents are processed on the first start, and any of the 20 can be sent from the list at the top.

By default simple rules replace the LLM, and a local test server replaces the mailbox.

![List of documents with statuses](docs/screenshots/documents.jpg)

## How it works

```mermaid
flowchart LR
  UP[Upload: PDF or photo] --> S[Store, skip the same file]
  EM[Email, IMAP] --> S
  S --> Q[Queue in PostgreSQL]
  Q --> T{Text in the file?}
  T -->|yes| X[Text from PDF]
  T -->|no| O[Straighten the photo, OCR]
  X --> L[LLM + JSON schema]
  O --> L
  L -->|invalid answer, up to 3 attempts| L
  L --> C[Checks and confidence in code]
  C -->|sums agree, values are certain| A[Ready to approve]
  C -->|anything else| R[Needs review]
  A --> H[A person approves]
  R --> H
  H --> DB[(PostgreSQL)]
  DB --> E[CSV / Google Sheets]
```

Decisions worth knowing about:

- **The model does not rate itself.** Confidence comes from facts: is the value really in the document, how well did OCR read exactly these words, do the sums agree. A value that is not in the document is marked as doubtful, so an invented one cannot pass quietly.
- **The model must not fix mistakes.** It copies what is printed. Code multiplies, adds up and reports the difference, so a supplier's error is visible instead of being smoothed over.
- **Arithmetic confirms OCR.** When rows, subtotal, VAT and total agree, the numbers were read correctly even from a bad photo. Names and descriptions have no such proof and need a clearer image.
- **Nothing is approved automatically.** A good document takes one click. A document with failed checks needs a correction or an explicit "Approve anyway", which stays in the history.
- **Nothing is lost.** If the LLM is down, the job is repeated three times and then the form is given to a person. An unreadable file ends up in the same place.
- **Files from strangers.** The type is decided by content, size and page count are limited, only rendered images are shown in the browser, and formulas in CSV cells are disarmed.

| Part | Where |
|---|---|
| Reading PDF, photo clean-up, OCR | [`backend/app/reading`](backend/app/reading) |
| LLM, schema, free mock | [`backend/app/extraction`](backend/app/extraction) |
| Arithmetic checks | [`backend/app/checks.py`](backend/app/checks.py) |
| Confidence and position of values | [`backend/app/evidence.py`](backend/app/evidence.py) |
| Interface | [`frontend/src`](frontend/src) |
| Evaluation | [`eval`](eval) |

Stack: Python 3.14, FastAPI, Tesseract, Vue 3 + TypeScript, PostgreSQL 17, Docker Compose.

## Accuracy

The set has 20 synthetic documents in Ukrainian, English, German and Polish: 12 PDFs and 8 imitated phone photos with tilt, shadows, blur and noise. Four of them are wrong on purpose: three with bad sums and one without a number.

```bash
docker compose run --rm tests python /eval/run.py
```

Result of the **free mock mode**, not of an LLM:

| Field | PDF | Photo |
|---|---|---|
| Type | 100% | 100% |
| Supplier | 100% | 100% |
| Tax ID | 100% | 87.5% |
| Number | 100% | 100% |
| Date | 100% | 100% |
| Currency | 100% | 100% |
| Without VAT | 100% | 100% |
| VAT | 100% | 100% |
| Total | 100% | 100% |
| Rows: description | 100% | 75% |
| Rows: quantity | 100% | 100% |
| Rows: price | 100% | 87.5% |
| Rows: amount | 100% | 100% |

- All values: **98.4%**.
- Sent to review: 7 of 20. All four wrong documents are among them.
- **Silent errors: 0.** No document with a wrong value was marked as ready. This is the number to watch, and CI fails if it grows.

What these numbers do not say: the rules and the review threshold were tuned on this same set, so real invoices will give lower accuracy in mock mode. The mode with Claude has not been measured yet, because it needs a paid key:

```bash
LLM_DRIVER=claude ANTHROPIC_API_KEY=... docker compose run --rm tests python /eval/run.py
```

![Metrics page](docs/screenshots/metrics.jpg)

The **Metrics** page shows the same for live work: processing time, share of documents without review, and how often people changed each field.

## Connect real services

Copy `.env.example` to `.env`, fill in what you need and run `docker compose up -d` again.

- **Claude:** `LLM_DRIVER=claude` and `ANTHROPIC_API_KEY`. The default model is `claude-haiku-5-5`, a cheap and fast model made for classification and extraction. Set another model in `ANTHROPIC_MODEL` if you need one. Invoice text is sent to the API, images are not.
- **Email:** the `IMAP_*` variables. Use a separate mailbox: the service marks messages as read.
- **Google Sheets:** create a service account with the Sheets API enabled, save its key as `secrets/google.json`, share the sheet with the address of the account and set `GOOGLE_SHEET_ID`. Every approved invoice becomes a row.
- **Before going public:** set your own `ADMIN_PASSWORD` and `DB_PASSWORD` before the first start, `DEMO_MODE=false`, and put the site behind HTTPS with `SESSION_SECURE_COOKIE=true`.

## Development

```bash
docker compose run --rm tests
```

```bash
cd frontend && npm ci && npm test
```

```bash
python3 scripts/smoke_test.py
```

The first command runs the linter and the backend tests with real OCR. Node 24 or newer is required for the second. The third needs a running demo and sends documents by upload and email. GitHub Actions does all of this and the evaluation on every push.

## Known limits

- The mock understands the layouts of the demo documents. Use an LLM for real ones.
- A missing optional value (tax number, VAT) is not reported, because many invoices really do not have it.
- Photos turned by 90° are straightened only if the camera saved the orientation. Handwriting is not supported.
- There is one user account. An approved document cannot be reopened.
- Google Sheets export is tested against a fake server, not a real sheet.
