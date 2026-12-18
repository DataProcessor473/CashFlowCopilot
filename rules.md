# CashFlow Copilot — Product, Engineering and AI Rules

These rules are mandatory for every team member and every code contribution.

## 1. Project and budget rules

1. The project is CashFlow Copilot for Goa Buildathon 27.
2. Submission deadline: 31 December 2026.
3. Team size: four members.
4. Budget before selection: ₹0.
5. Do not buy API credits, subscriptions, domains, hosting or paid software.
6. Prefer free/open-source and local tools.
7. Ask the team before adding any dependency or service that could incur a cost.
8. Do not claim a feature works until it has been implemented and tested.

## 2. Product scope rules

1. Prioritize the hackathon MVP: invoice capture, payment import, reconciliation, exception detection, dashboard and human-reviewed drafts.
2. Build a working end-to-end flow before adding optional advanced features.
3. Treat WhatsApp, Tally, Zoho, live bank connectivity and production SaaS billing as future integrations unless a genuinely free, authorized route is confirmed.
4. Clearly distinguish prototype functionality from future plans.
5. Use synthetic data in demos and screenshots.

## 3. Financial correctness rules

1. Financial arithmetic must be performed by deterministic backend code, never guessed by an LLM.
2. Use Python `Decimal` or integer minor units for money. Avoid binary floating-point for financial calculations.
3. Only confirmed payment allocations reduce an invoice's outstanding balance.
4. A suggested match is not a confirmed match.
5. Never allocate the same transaction value twice.
6. Handle partial payments explicitly.
7. If payment exceeds the invoice balance, flag it for review; do not silently discard or misapply the excess.
8. Show currency clearly and do not combine different currencies in a total.
9. Dashboard totals must be calculated from database records, not hardcoded values.
10. Every financial total should be traceable to its underlying invoices and confirmed payment allocations.

## 4. AI rules

1. AI may explain, summarize, classify and draft.
2. AI must not invent invoices, payments, customers, dates, balances or document contents.
3. Retrieve relevant records before answering questions about business data.
4. If records are missing or ambiguous, say so.
5. Use deterministic functions for totals, aging and payment status.
6. Treat OCR output as unverified until a human checks it.
7. Do not let an LLM run arbitrary SQL or unrestricted system commands.
8. Do not let an LLM approve its own recommendations or trigger external actions.
9. Clearly label generated text as AI-generated.
10. If the local model is unavailable, the core finance workflow must continue to work without it.

## 5. Human approval rules

1. Payment reminders and dispute-resolution messages are drafts by default.
2. A human must review and explicitly approve a draft.
3. The MVP records approval locally; it does not send real messages.
4. Reconciliation suggestions require human confirmation when ambiguous.
5. Record approval/rejection decisions in the audit log.

## 6. Document and data rules

1. Validate file type, file size and parsing results.
2. Use safe generated filenames; do not trust uploaded filenames as filesystem paths.
3. Do not overwrite an existing source document silently.
4. Preserve extraction status and source information.
5. Mark manually entered, OCR-extracted and CSV-imported values distinctly.
6. Do not expose real financial records in public demos.
7. Do not commit uploaded documents, secrets or local database files to Git.

## 7. Coding rules

1. Keep the code beginner-readable and modular.
2. Use meaningful names and small functions.
3. Keep API routes thin; put business logic in services.
4. Validate input at API boundaries.
5. Return useful errors; do not hide failures.
6. Add tests for financial calculations and reconciliation.
7. Do not duplicate business rules in frontend and backend. Backend is authoritative.
8. Keep configuration out of source code.
9. Use Git commits with clear messages.
10. Update `tasks.md` and `memory.md` when project decisions or task status changes.

## 8. Collaboration rules

1. One person owns each task, but all members review the end-to-end demo.
2. Agree on API contracts before frontend/backend integration.
3. Do not edit another member's module without communicating.
4. Merge tested work regularly.
5. Report blockers early.
6. Keep the final demo reproducible on a clean setup.

## 9. Claims and presentation rules

1. Never call sample data live customer data.
2. Never claim live bank integration when using CSV import.
3. Never claim a prediction is guaranteed.
4. Never claim fraud has been proven by an anomaly flag.
5. Explain limitations honestly.
6. Demonstrate working functionality rather than listing unimplemented features.
