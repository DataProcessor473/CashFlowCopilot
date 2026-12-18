# CashFlow Copilot — Product Requirements Document

**Project:** CashFlow Copilot  
**Context:** Goa Buildathon 27  
**Submission deadline:** 31 December 2026  
**Team size:** 4  
**Initial budget:** ₹0 until the team is selected  
**Status:** Hackathon MVP planning

## 1. Product summary

CashFlow Copilot is an AI-assisted accounts receivable and payment-intelligence application for businesses that sell to other businesses. It helps finance teams understand why customer payments are delayed, reconcile incoming payments against invoices, identify missing or inconsistent documents, and prepare recommended follow-up actions.

**One-line value proposition:** CashFlow Copilot helps businesses discover why their money is stuck and what they can do next.

The hackathon version is a working software prototype. It is not a production accounting system and must not claim to move money, access bank accounts directly, or send messages without an authorized integration and human approval.

## 2. Problem

Wholesalers, distributors, manufacturers and other B2B businesses often manage invoices, purchase orders, delivery receipts and payment records across different files and systems. Staff may need to manually:
- Check which invoices are unpaid or partly paid.
- Match bank statement entries to customer invoices.
- Find missing supporting documents.
- Investigate differences between invoice and purchase-order values.
- Prepare reminders or dispute-resolution messages.

This work is repetitive, time-consuming and prone to mistakes. Delayed investigation can delay collections and make cash-flow planning harder.

## 3. Target users

Primary users:
- Small and medium-sized B2B businesses.
- Wholesalers and distributors.
- Manufacturers supplying other businesses.
- Owners, accountants and accounts-receivable staff.

Hackathon demo persona: a finance employee at a distributor who needs to review invoices, imported payment transactions and document exceptions.

## 4. Goals

### Hackathon MVP goals
1. Let a user add or upload invoice information.
2. Extract key fields from a supported invoice file using OCR where feasible.
3. Store invoices and payment transactions in a local database.
4. Match transactions to invoices using transparent deterministic rules.
5. Correctly calculate outstanding balances and partial payments.
6. Flag missing documents, duplicates and amount mismatches.
7. Present results in a clear dashboard.
8. Provide an AI assistant that answers questions using retrieved application records.
9. Generate follow-up message drafts that require human approval.

### Success criteria
- A complete demo flow can be run locally without paid services.
- The demo can show at least one fully paid invoice, one partially paid invoice, one overdue invoice and one exception.
- Every displayed balance can be traced to stored invoice and payment records.
- The app distinguishes confirmed matches from suggested matches and unmatched transactions.
- AI-generated text is labelled as a draft and cannot trigger an external action.
- The team can explain the architecture, limitations and safety controls.

## 5. Out of scope for the hackathon MVP

Do not attempt these before the core workflow works:
- Direct bank-account connectivity or automatic bank transfers.
- Production WhatsApp messaging.
- Paid accounting integrations or paid cloud AI APIs.
- Multi-tenant production SaaS billing.
- Legally or financially authoritative tax/accounting advice.
- Autonomous sending of reminders or dispute responses.
- Guaranteed prediction of customer payment dates.
- Production-grade fraud detection.

These may be future roadmap items after selection and validation.

## 6. Core user journey

1. User opens the local application.
2. User views the dashboard and sample/demo workspace.
3. User uploads an invoice or enters invoice details manually.
4. The system extracts or accepts invoice fields and asks the user to verify them.
5. User imports payment transactions from a supported CSV file or enters them manually.
6. Reconciliation logic suggests matches using amount, reference, customer and date signals.
7. User reviews and confirms or rejects suggested matches.
8. The system calculates paid amount, remaining balance and payment status.
9. The exception panel identifies missing documents, duplicate invoice numbers and mismatches.
10. The AI assistant answers questions from the saved records and drafts a follow-up message.
11. A human reviews and approves or rejects the draft. In the MVP, approval records the decision; it does not send a real message.

## 7. Functional requirements

### FR-01: Invoice management
- Create, view and update invoice records.
- Store invoice number, customer, issue date, due date, currency, total amount and document status.
- Prevent accidental duplicate records; flag likely duplicates for review rather than silently deleting them.

### FR-02: Document upload and extraction
- Accept a clearly documented set of file types, initially PDF and common image formats if supported by the implementation.
- Use local OCR where practical.
- Extract fields such as invoice number, seller/customer names, dates, GSTIN when present, subtotal, tax and total.
- Show extracted values with a verification step. OCR output is not trusted until reviewed.
- If extraction fails, allow manual entry.

### FR-03: Payment import
- Support a documented CSV template for the demo.
- Store transaction date, description/reference, amount, direction and optional payer information.
- Validate malformed rows and report them to the user.
- Do not represent imported CSV data as a live bank connection.

### FR-04: Payment reconciliation
- Suggest possible invoice matches using explicit rules.
- Support full payments, partial payments and multiple transactions against one invoice.
- Avoid double-counting a transaction.
- Allow a user to confirm or reject a suggested match.
- Keep unmatched transactions visible for investigation.

### FR-05: Balance and status calculations
- Calculate paid amount from confirmed allocations only.
- Calculate outstanding amount as invoice total minus confirmed allocated payments, subject to validation against overpayment.
- Support statuses such as Draft, Unpaid, Partially Paid, Paid, Overdue and Needs Review.
- Use a consistent date and currency policy throughout the application.

### FR-06: Exception detection
- Flag missing required supporting documents.
- Flag duplicate invoice identifiers within the relevant business/vendor context.
- Flag differences between invoice and purchase-order values when both are available.
- Flag overpayments, ambiguous matches and suspiciously inconsistent data as review items, not as proven fraud.

### FR-07: Dashboard
- Show total outstanding, overdue amount, partially paid invoices, unmatched transactions and open exceptions.
- Provide invoice and customer lists with search/filter options.
- Clearly mark sample data and demo figures.

### FR-08: AI finance assistant
- Accept natural-language questions about the current workspace.
- Retrieve relevant records from the application before generating an answer.
- Include the basis for numerical answers (for example, invoice IDs or a list of records).
- If data is missing, say so rather than inventing an answer.
- Financial arithmetic must be performed by application code, not guessed by the language model.

### FR-09: Action drafts and human approval
- Generate editable payment reminder or missing-document request drafts.
- Show the target customer, related invoice(s), reason and draft content.
- Require explicit human approval.
- In the MVP, approval is recorded locally only. No external message is sent.

### FR-10: Auditability
- Record important user actions such as invoice creation, match confirmation/rejection and draft approval/rejection.
- Show whether a value was manually entered, OCR-extracted or imported.
- Keep enough information to explain why a reconciliation suggestion was made.

## 8. Non-functional requirements

- Local-first operation; core demo should work without paid cloud services.
- Clear error messages and input validation.
- Simple, responsive interface suitable for a laptop demo.
- No secrets or API keys committed to Git.
- Use synthetic/demo financial data in public demonstrations.
- Keep AI output separate from verified financial records.
- Provide setup instructions that another team member can follow.

## 9. MVP acceptance checklist

- [ ] Application starts locally using documented commands.
- [ ] User can create and view invoices.
- [ ] User can import the sample payment CSV.
- [ ] Partial-payment calculation produces the expected balance.
- [ ] Reconciliation suggestions can be reviewed and confirmed.
- [ ] Missing-document and duplicate flags appear correctly.
- [ ] Dashboard totals agree with database records.
- [ ] AI assistant answers only from available workspace data.
- [ ] Reminder draft requires human approval.
- [ ] Demo uses clearly labelled synthetic data.

## 10. Risks and mitigations

| Risk | Mitigation |
|---|---|
| OCR extracts incorrect values | Show confidence/review step; permit manual correction |
| Wrong payment match | Suggest first; require human confirmation |
| LLM invents financial values | Retrieve records and calculate totals in backend code |
| Time runs out | Prioritize invoice, CSV import, reconciliation and dashboard |
| Paid service becomes necessary | Replace with local/open-source option or mark as future work |
| Demo data is mistaken for real data | Label all synthetic records prominently |

## 11. Future roadmap (after selection)

- Better OCR and document classification.
- Cash-flow forecasting using historical, verified payment data.
- Customer payment-behaviour risk indicators.
- WhatsApp Business integration with approved templates and consent.
- Authorized TallyPrime/Zoho Books integrations.
- Multi-business accounts, access controls, secure cloud hosting and backups.
- More comprehensive audit logs and security testing.

## 12. Business model hypothesis

The earlier concept considered a subscription around ₹1,999 per month. This is only a hypothesis to validate after the hackathon; it is not a confirmed price, revenue or profitability claim. Do not spend money to implement billing for the hackathon.
