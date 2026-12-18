# CashFlow Copilot — Task Plan

**Deadline:** 31 December 2026  
**Budget:** ₹0 until selection  
**Team:** 4 members

## Priority legend

- P0 — Must work for submission/demo.
- P1 — Important if time permits.
- P2 — Future/after selection.

## Workstreams

| Workstream | Suggested owner | Main responsibility |
|---|---|---|
| Frontend | Member 1 | React UI, navigation, dashboard, forms |
| Backend | Member 2 | FastAPI, database, API contracts |
| AI and documents | Member 3 | OCR, extraction, grounded assistant |
| Reconciliation and QA | Member 4 | CSV import, matching rules, tests, integration |

All members must review the final flow and understand the project.

## Phase 0 — Project setup (P0)

- [ ] Create Git repository.
- [ ] Create `frontend` and `backend` folders.
- [ ] Create Python virtual environment.
- [ ] Initialize React + Vite.
- [ ] Install and configure Tailwind CSS.
- [ ] Configure FastAPI health endpoint.
- [ ] Configure SQLite connection.
- [ ] Add `.gitignore`.
- [ ] Add README with exact setup commands.
- [ ] Confirm every member can run the project.

## Phase 1 — Data foundation (P0)

- [ ] Define Invoice model.
- [ ] Define PaymentTransaction model.
- [ ] Define PaymentAllocation model.
- [ ] Define Document model.
- [ ] Define ActionDraft model.
- [ ] Define AuditEvent model.
- [ ] Add database initialization/migrations approach.
- [ ] Create synthetic demo dataset.
- [ ] Add tests for money calculations.

## Phase 2 — Core UI and APIs (P0)

- [ ] Build app shell and navigation.
- [ ] Build overview dashboard.
- [ ] Build invoice list and detail page.
- [ ] Build manual invoice form.
- [ ] Build payment list.
- [ ] Build CSV import UI and API.
- [ ] Build exception list.
- [ ] Connect frontend to backend.
- [ ] Add loading, empty and error states.

## Phase 3 — Documents and OCR (P0/P1)

- [ ] Implement safe document upload.
- [ ] Validate allowed file types and size.
- [ ] Extract text from text-based PDF where possible.
- [ ] Add local Tesseract OCR if installation and time permit.
- [ ] Parse invoice number, customer, dates and amount.
- [ ] Show extracted values for human verification.
- [ ] Support manual correction.
- [ ] Flag duplicate invoice candidates.
- [ ] Flag missing required supporting documents.

## Phase 4 — Reconciliation (P0)

- [ ] Define supported payment CSV format.
- [ ] Import and validate transactions.
- [ ] Find candidate invoices.
- [ ] Implement transparent matching signals.
- [ ] Suggest matches with reasons.
- [ ] Confirm/reject suggested matches.
- [ ] Prevent duplicate allocation.
- [ ] Support partial payments.
- [ ] Calculate remaining balances using Decimal/minor units.
- [ ] Flag unmatched and overpaid transactions.
- [ ] Add unit tests for all important cases.

## Phase 5 — AI assistant and approval (P0/P1)

- [ ] Add backend functions to retrieve invoices, payments and exceptions.
- [ ] Implement deterministic answers for key financial questions.
- [ ] Connect Ollama optionally for natural-language explanations.
- [ ] Ensure LLM receives retrieved facts, not unrestricted database access.
- [ ] Add missing-data response behaviour.
- [ ] Generate reminder drafts.
- [ ] Add edit/approve/reject controls.
- [ ] Record decisions in audit events.
- [ ] Confirm no real external message is sent.

## Phase 6 — Demo and submission (P0)

- [ ] Load coherent synthetic business data.
- [ ] Test the full user journey from invoice to payment issue to draft.
- [ ] Verify dashboard totals against database records.
- [ ] Fix critical bugs.
- [ ] Prepare architecture diagram.
- [ ] Prepare problem/solution and innovation explanation.
- [ ] Prepare screenshots or demo recording if required.
- [ ] Prepare setup instructions and limitations.
- [ ] Confirm required submission materials and upload before 31 December 2026.

## Optional enhancements (P1/P2)

- [ ] Cash-flow forecast based on sufficient historical data.
- [ ] Customer payment-delay indicators.
- [ ] More advanced document classification.
- [ ] WhatsApp Business integration (only with authorized access and no-cost feasibility confirmed).
- [ ] TallyPrime/Zoho Books integration (authorized API/export only).
- [ ] Multi-user roles and production security.
- [ ] Cloud deployment after selection and budget approval.

## Definition of done

A task is done only when:
1. The feature works in the running application.
2. Inputs are validated and errors handled.
3. Important logic has been tested.
4. The frontend and backend agree on the data contract.
5. No paid dependency or service has been introduced without team approval.
6. Documentation is updated where needed.

## Daily team update

Each member reports:
- Completed:
- Working on:
- Blocked by:
- Files/modules changed:
- Help needed:
