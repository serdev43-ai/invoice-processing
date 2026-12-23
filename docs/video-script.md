# Demo video, about 90 seconds

Before recording: `docker compose down -v`, `docker compose up`, log in, switch the interface to English. `down -v` deletes the demo database.

| Time | Screen | Say |
|---|---|---|
| 0:00 | List of documents | "Accountants retype invoices by hand. This service does the typing and leaves the checking to a person." |
| 0:10 | Drop `13-uk-photo.jpg` from `eval/documents` onto the page | "Here is a phone photo of a Ukrainian invoice." |
| 0:20 | Open the document, click several fields | "Every value is linked to its place in the document. The sums agree, so it is ready." |
| 0:32 | Approve | "One click, and it is in the database." |
| 0:38 | Open `16-uk-photo-wrong-row.jpg` | "Here the supplier made a mistake: five times 1,240 is 6,200, not 6,700. The model copied it, the code caught it." |
| 0:52 | Correct the row, the subtotal, VAT and total, approve | "I correct it, the checks run again, and the change stays in the history." |
| 1:05 | Export CSV | "Approved invoices go to CSV or Google Sheets." |
| 1:12 | Metrics | "The service counts how often people correct each field." |
| 1:20 | README, accuracy table | "Accuracy is measured on 20 documents in CI. The main rule: no wrong document may pass silently." |
