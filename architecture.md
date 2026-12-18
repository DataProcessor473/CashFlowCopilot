# CashFlow Copilot — Technical Architecture

**Architecture style:** Local-first modular web application  
**Hackathon stack:** React + Vite, FastAPI, SQLite, local OCR and optional local LLM  
**Cost constraint:** ₹0 until selection

## 1. High-level architecture

```text
                 USER
                  |
                  v
       React + Vite Frontend
       - Dashboard
       - Invoice workspace
       - Payment workspace
       - Exceptions
       - AI assistant
                  |
             HTTP / JSON
                  |
                  v
          FastAPI Backend
       - API routes
       - Validation
       - Business services
       - Authentication boundary (if implemented)
                  |
        +---------+----------+
        |         |          |
        v         v          v
     SQLite   OCR service  AI service
     records  Tesseract    Ollama (optional)
        |         |          |
        +---------+----------+
                  |
                  v
      Reconciliation + Rules Engine
      - Match suggestions
      - Balance calculations
      - Exception detection
      - Approval records
```

## 2. Technology choices

| Layer | Choice | Reason |
|---|---|---|
| Frontend | React + Vite | Fast setup and local development |
| Styling | Tailwind CSS | Consistent UI without paid tooling |
| Charts | Recharts (optional) | Dashboard visualizations |
| Backend | Python + FastAPI | Python ecosystem and typed APIs |
| Database | SQLite | Zero-cost local persistence for MVP |
| ORM/data access | SQLAlchemy or SQLModel | Structured database access |
| OCR | Tesseract + Python wrapper | Local OCR without per-page API fees |
| AI | Ollama with an available local model | Optional local inference |
| File handling | Local filesystem during MVP | Avoid paid object storage |
| Version control | Git + GitHub | Collaboration and change history |

Use only libraries that are free/open-source under licenses acceptable to the team. Verify license terms before distributing the application.

## 3. Suggested repository structure

```text
D:\CashFlowCopilot\
|-- PRD.md
|-- architecture.md
|-- rules.md
|-- design.md
|-- tasks.md
|-- memory.md
|-- README.md
|-- .gitignore
|-- frontend\
|   |-- package.json
|   |-- src\
|       |-- components\
|       |-- pages\
|       |-- services\
|       |-- styles\
|-- backend\
|   |-- app\
|       |-- main.py
|       |-- api\
|       |-- models\
|       |-- schemas\
|       |-- services\
|       |-- core\
|   |-- tests\
|   |-- requirements.txt
|-- data\
|   |-- demo\
|   |-- uploads\
|-- docs\
```

The six project documents are stored at the repository root. Create the code folders as implementation begins.

## 4. Backend modules

### API layer
Responsible for HTTP endpoints, request validation, response formatting and error handling.

Suggested endpoint groups:
- `/api/health`
- `/api/dashboard`
- `/api/invoices`
- `/api/payments`
- `/api/reconciliation`
- `/api/exceptions`
- `/api/documents`
- `/api/assistant`
- `/api/action-drafts`

### Service layer
- `invoice_service`: invoice creation, updates and retrieval.
- `document_service`: upload validation, OCR and extraction review.
- `payment_service`: CSV import and transaction management.
- `reconciliation_service`: candidate scoring and allocation.
- `calculation_service`: balances, aging and dashboard totals.
- `exception_service`: duplicate, missing-document and mismatch checks.
- `assistant_service`: retrieval of records and LLM response generation.
- `approval_service`: draft approval/rejection and audit events.

Keep financial calculations independent of the LLM.

## 5. Core data model

### Invoice
- `id` (internal primary key)
- `invoice_number`
- `customer_name`
- `customer_reference` (optional)
- `issue_date`
- `due_date`
- `currency`
- `total_amount`
- `purchase_order_number` (optional)
- `document_path` (optional)
- `extraction_status`
- `review_status`
- `created_at`

### PaymentTransaction
- `id`
- `transaction_reference` (optional)
- `transaction_date`
- `description`
- `payer_name` (optional)
- `amount`
- `currency`
- `source` (CSV/manual)
- `import_batch_id` (optional)
- `created_at`

### PaymentAllocation
- `id`
- `payment_transaction_id`
- `invoice_id`
- `allocated_amount`
- `match_method`
- `match_score` (optional)
- `status` (suggested/confirmed/rejected)
- `reviewed_at` (optional)

### Document
- `id`
- `invoice_id` (optional until linked)
- `document_type`
- `file_path`
- `extraction_json` (optional)
- `verification_status`
- `uploaded_at`

### ActionDraft
- `id`
- `customer_name`
- `related_invoice_ids`
- `draft_type`
- `draft_text`
- `status` (draft/approved/rejected)
- `reviewed_at` (optional)

### AuditEvent
- `id`
- `actor`
- `action`
- `entity_type`
- `entity_id`
- `details_json`
- `created_at`

Use decimal-safe numeric handling for money (for example, integer minor units or Python Decimal). Do not use binary floating-point arithmetic for financial balances.

## 6. Reconciliation flow

1. Import payment transaction.
2. Find candidate open invoices using reference, customer and currency.
3. Score candidates using transparent signals:
   - Exact invoice/reference match.
   - Customer or payer name similarity.
   - Amount equals outstanding balance.
   - Transaction date is plausible relative to invoice dates.
4. Return ranked suggestions and reasons.
5. User confirms or rejects each suggestion.
6. Only confirmed allocations affect paid and outstanding totals.
7. Preserve unmatched transactions for later review.

Do not auto-confirm ambiguous matches. Prevent the same transaction amount from being allocated more than once.

## 7. Document processing flow

1. Validate file type and size.
2. Save file in the local uploads directory using a safe generated filename.
3. Extract text directly from text-based PDFs where possible.
4. Use Tesseract for scanned images/PDF pages if installed.
5. Parse likely invoice fields.
6. Store extracted data as unverified.
7. Present extracted values for human verification.
8. Only verified values become trusted invoice fields.

## 8. AI assistant flow

1. Receive the user's question.
2. Identify the type of question (outstanding, overdue, customer, invoice, exception).
3. Query the database through controlled backend functions.
4. Calculate any totals using deterministic Python code.
5. Provide only the relevant retrieved facts to the local LLM for explanation, if available.
6. Return the answer with record references and a note when data is incomplete.
7. If Ollama is unavailable, provide rule-based summaries or a clear unavailable message.

Never let the model execute arbitrary SQL, change financial records, approve actions or send messages.

## 9. Local runtime

Suggested development ports:
- Frontend: `http://localhost:5173`
- Backend: `http://127.0.0.1:8000`
- FastAPI docs: `http://127.0.0.1:8000/docs`
- Ollama: local default service, if installed and running.

These are development defaults, not public production URLs.

## 10. Security and privacy

- Keep uploaded documents local during the MVP.
- Do not use real customer financial records in the public demo.
- Do not commit `.env`, API keys, private documents or database files.
- Validate file extensions and actual file content; generate server-side filenames.
- Limit upload size and handle parsing errors.
- Avoid logging full bank account numbers, GSTINs or sensitive document contents.
- Use synthetic demo data.
- Production deployment requires authentication, authorization, encryption, secure backups and a security review.

## 11. Deployment strategy

For the submission prototype, run locally on the team's laptop. Record a demo video or screenshots as a backup if the event submission portal permits them. Do not pay for hosting or a domain before selection.

## 12. Architecture decisions

- Start with a modular monolith, not microservices.
- Start with SQLite, not a paid hosted database.
- Use CSV import instead of claiming live bank integration.
- Use local OCR and optional Ollama.
- Make all matching suggestions reviewable.
- Keep an adapter boundary around OCR and LLM providers so alternatives can be swapped later.
