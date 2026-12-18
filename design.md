# CashFlow Copilot — UI/UX Design Specification

## 1. Design direction

Create a polished, trustworthy financial operations dashboard. The interface should feel modern and professional, with a dark-first theme, restrained purple/cyan accents, clear typography and high-contrast financial information.

The design must prioritize clarity and trust over decoration. Avoid excessive gradients, glowing effects, cluttered cards and fake-looking charts.

## 2. Main navigation

Use a persistent left sidebar on desktop and a compact responsive navigation on smaller screens.

Navigation:
1. Overview
2. Invoices
3. Payments
4. Reconciliation
5. Documents
6. Exceptions
7. AI Finance Assistant
8. Action Drafts
9. Settings (basic/demo)

## 3. Overview dashboard

Top bar:
- Product name and logo mark.
- Current workspace label: Demo Business.
- Search.
- User/profile placeholder.

KPI cards:
- Total outstanding.
- Overdue amount.
- Partially paid invoices.
- Unmatched transactions.
- Open exceptions.

All numbers must come from the database. If sample data is loaded, display a visible `DEMO DATA` label.

Dashboard sections:
- Outstanding receivables trend (only if data supports it).
- Recent invoices.
- Recent payment transactions.
- Priority exceptions.
- AI Finance Manager summary.

Avoid fabricated trend history. If there is not enough data, show an empty state or clearly labelled sample chart.

## 4. Invoices page

Table columns:
- Invoice number.
- Customer.
- Issue date.
- Due date.
- Invoice amount.
- Paid amount.
- Outstanding amount.
- Status.
- Actions.

Interactions:
- Search by invoice number/customer.
- Filter by status.
- Open invoice detail.
- Add invoice manually.
- Upload invoice document.
- Review OCR-extracted fields before saving.

Invoice detail should show:
- Invoice metadata.
- Uploaded supporting documents.
- Payment allocations.
- Outstanding balance.
- Exceptions and activity history.

## 5. Payments page

Show imported transactions in a table:
- Transaction date.
- Reference.
- Payer/description.
- Amount.
- Currency.
- Import source.
- Match status.

Provide a CSV import action with a downloadable/example CSV format and clear validation errors. State explicitly that this is a file import, not a live bank connection.

## 6. Reconciliation page

Use a review queue:
- Unmatched or suggested transaction.
- Candidate invoice(s).
- Suggested amount.
- Match reasons.
- Confidence/score, if implemented and explained.
- Confirm and Reject actions.

Show a clear difference between:
- Suggested.
- Confirmed.
- Rejected.
- Unmatched.

Never make a suggested match look final. Confirmation should update the invoice balance and create an audit event.

## 7. Documents and exceptions

Documents:
- File name.
- Document type.
- Related invoice.
- Extraction/verification status.
- Uploaded date.

Exceptions:
- Missing document.
- Duplicate invoice candidate.
- Invoice/PO amount mismatch.
- Ambiguous payment match.
- Possible overpayment.

Each exception should explain what was found and what action the user can take. Use neutral wording such as `Needs review`, not `Fraud detected`, unless fraud is actually established.

## 8. AI Finance Assistant

Chat panel with suggested questions:
- How much is currently outstanding?
- Which invoices are overdue?
- Which payments are unmatched?
- Which invoices have missing documents?
- Show customers with the highest outstanding balances.

Answers should:
- Be based on retrieved database records.
- Show the calculation/source records where practical.
- Say when information is unavailable.
- Never invent numbers.

Show a small label such as `Based on workspace records`. If the local LLM is unavailable, provide a useful fallback or explain that AI assistance is offline.

## 9. Action drafts and approval

Each draft displays:
- Customer.
- Related invoice.
- Reason for follow-up.
- Editable message.
- Status.

Actions:
- Edit.
- Approve.
- Reject.

In the hackathon MVP, approval records the decision only. Do not display a fake `Message sent` success state.

## 10. Visual system

Suggested palette:
- App background: deep charcoal/navy.
- Surface: slightly lighter slate.
- Primary accent: purple.
- Secondary accent: cyan.
- Success: green used sparingly.
- Warning: amber.
- Error: red.
- Text: high-contrast near-white with muted secondary text.

Use consistent spacing, rounded corners and subtle borders. Keep typography readable. Use tabular numerals for money.

## 11. Responsive and accessibility requirements

- Desktop-first for the hackathon demo, but support tablet widths.
- Tables should scroll or adapt on narrow screens.
- Every action must have a visible label or accessible name.
- Do not rely on color alone to communicate status.
- Provide loading, empty, success and error states.
- Use keyboard-accessible controls and visible focus indicators.

## 12. Demo experience

Prepare a preloaded synthetic workspace with:
- One unpaid invoice.
- One partially paid invoice.
- One paid invoice.
- One overdue invoice.
- One unmatched payment.
- One missing delivery receipt.
- One invoice/PO mismatch.
- At least one reminder draft awaiting approval.

Clearly mark the workspace as sample data. The demo should tell one coherent story from document upload through payment investigation and approved draft.
