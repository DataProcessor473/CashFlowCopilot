# CashFlow Copilot — Project Memory and Decision Log

This file is the concise source of truth for project decisions. Update it when the team makes a meaningful change.

## 1. Confirmed project identity

- Project name: **CashFlow Copilot**.
- Event: **Goa Buildathon 27**.
- Team has explicitly selected CashFlow Copilot as its project.
- An earlier alternative project idea is not the current project.
- Submission deadline: **31 December 2026**.
- Team size: **4 members**.
- Budget before selection: **₹0**.
- Current stage: planning and hackathon MVP development.

## 2. Product definition

CashFlow Copilot is an AI-assisted accounts receivable and payment-intelligence platform. It helps B2B businesses understand delayed payments, read invoice documents, reconcile incoming payments, identify missing documents and mismatches, and prepare follow-up drafts for human approval.

Core message: **Find out why business payments are stuck and what to do next.**

Target users:
- Wholesalers.
- Distributors.
- Manufacturers.
- Small and medium-sized B2B businesses.
- Owners and accounts-receivable teams.

## 3. Confirmed MVP priorities

1. Invoice creation/upload and key-field extraction.
2. Payment transaction import through CSV/manual entry.
3. Payment reconciliation, including partial payments.
4. Missing-document, duplicate and amount-mismatch detection.
5. Dashboard with real totals from stored records.
6. AI assistant grounded in actual application data.
7. Human-reviewed reminder/dispute drafts.

Optional if time permits:
- Cash-flow forecasting.
- Customer payment behaviour indicators.
- WhatsApp integration.
- Accounting software integrations.
- Advanced anomaly detection.

## 4. Confirmed technology direction

- Frontend: React + Vite.
- Styling: Tailwind CSS.
- Backend: Python + FastAPI.
- Database: SQLite for the local MVP.
- OCR: Tesseract/local document extraction where feasible.
- AI: Ollama/local model where feasible.
- Charts: Recharts if needed.
- Version control: Git + GitHub.
- Development environment: Windows laptop and VS Code.

These are the current proposed choices. If a technical blocker requires a change, record the reason and update the architecture document.

## 5. Non-negotiable constraints

- Spend ₹0 until the team is selected.
- Do not add paid APIs, credits, hosting, domains or subscriptions.
- Prefer local and open-source tools.
- Do not claim CSV import is live bank integration.
- Do not claim an unimplemented feature is complete.
- Use synthetic demo financial records.
- Financial calculations must be deterministic and testable.
- AI-generated drafts require human approval.
- No external messages or financial transactions are sent by the MVP.

## 6. Team responsibility proposal

| Member | Ownership |
|---|---|
| Member 1 | Frontend and dashboard |
| Member 2 | Backend and database |
| Member 3 | AI and OCR |
| Member 4 | Reconciliation, testing and integration |

Replace these role labels with actual team member names only after the team confirms ownership.

## 7. Important product and safety decisions

- Suggested payment matches do not change balances until confirmed.
- Only confirmed payment allocations reduce invoice outstanding amounts.
- Use Decimal or integer minor units for money.
- OCR results remain unverified until reviewed.
- AI must not invent financial values.
- Backend code calculates totals; the LLM explains retrieved results.
- Approval in the MVP records a decision; it does not send a message.
- Exception flags indicate items to investigate, not proof of fraud.

## 8. Demo story

Use a synthetic distributor example:
- Invoice total: ₹1,00,000.
- Confirmed payment: ₹40,000.
- Outstanding: ₹60,000.
- Required delivery receipt: missing.
- System detects the partial payment and missing receipt.
- System prepares a polite request for the missing document.
- Owner reviews and approves the draft.
- The app records the approval without sending an external message.

Verify all displayed figures using the actual application records before presenting.

## 9. Business model hypothesis

An earlier concept proposed a subscription price of ₹1,999/month and estimated contribution/break-even figures. These are unvalidated business-plan assumptions, not actual revenue or proven economics. Do not spend time implementing billing before selection.

## 10. Change log

| Date | Decision |
|---|---|
| 18 Dec 2026 | Team confirmed CashFlow Copilot for Goa Buildathon 27 |
| 18 Dec 2026 | ₹0 spending constraint until selection |
| 18 Dec 2026 | Four-member team |
| 18 Dec 2026 | Local-first MVP stack proposed |

## 11. Update instructions

When a decision changes:
1. Confirm it with the team.
2. Update this file.
3. Update the affected PRD, architecture, rules, design or tasks file.
4. Record the date and reason in the change log.
