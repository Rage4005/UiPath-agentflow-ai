# AgentFlow AI — Technical Architecture Documentation

**AgentFlow AI** is an enterprise customer support automation platform combining deterministic or LLM-backed ticket triage, mandatory human-in-the-loop approval governance, audit logging, and real **UiPath Automation Cloud Orchestrator** job execution.

---

## Architecture Diagram

See [`docs/architecture.mmd`](architecture.mmd) (embedded below):

```mermaid
flowchart TB
    subgraph FE["Frontend Layer (React + TypeScript + Vite :5173)"]
        AUTH["AuthPage (Sign In / Register)"]
        CTX["AuthContext (JWT + Role Resolution)"]
        AUTH --> CTX

        subgraph CP["Customer Entry Point (CustomerPortal)"]
            CHAT["SupportChat (AI Support Concierge)"]
            MODAL["CreateTicketModal (Structured Form)"]
            CTKT["Ticket History & Stepper"]
        end

        subgraph AD["Admin Entry Point (AdminDashboard)"]
            KPI["Operations Overview & KPIs"]
            APPR["Approval Queue & Governance Controls"]
            EXEC["Execution Dispatch & History"]
            OLRES["Order Status Lookup Result Panel"]
            AUDIT["Audit History & Event Timeline"]
        end

        CTX -->|"role: customer"| CP
        CTX -->|"role: admin / agent"| AD
    end

    subgraph BE["Backend Layer (FastAPI Python :8000)"]
        API["FastAPI Routes (/api/health, /auth, /tickets, /chat/assist, /admin)"]
        TSVC["TicketService (Dedup, Triage, Approval Gate, Execution)"]

        subgraph AI["AI Provider Abstraction (AISupportEngine)"]
            HEUR["HeuristicAIProvider (Default Local Engine)"]
            OAI["OpenAICompatibleAIProvider (Optional LLM)"]
            GUARD["Policy Guardrails & Claim Sanitizer"]
            OREF["Order Ref Extractor (order_reference.py)"]
            HEUR --> GUARD
            OAI --> GUARD
            GUARD --> OREF
        end

        subgraph NORM["Normalization & Validation"]
            ONORM["Output Normalizer (output_normalization.py)"]
            OLPARSE["OrderLookupResultOut Parser"]
            MOCK["Mock Order Catalog (mock_orders.json / mock_orders.py)"]
            ONORM --> OLPARSE
        end

        API --> TSVC
        TSVC --> AI
        TSVC --> NORM
    end

    subgraph DB["Persistence Layer (Repository Abstraction)"]
        SQLITE[("SQLite Local DB (Default: SqliteRepository)")]
        SUPA[("Supabase PostgreSQL + Auth (Optional: Migrations 001-005)")]
        TSVC -->|"STORAGE_MODE=local"| SQLITE
        TSVC -.->|"STORAGE_MODE=supabase"| SUPA
    end

    subgraph UIP["UiPath Automation Cloud Orchestrator (Folder: Shared)"]
        OAUTH["OAuth 2.0 Client Credentials (identity_/connect/token)"]
        PROV["UiPathOrchestratorProvider (ExternalExecutionProvider)"]
        REL["Dynamic Release Discovery (GET /odata/Releases)"]

        OAUTH --> PROV
        REL --> PROV

        subgraph FLOW_ORDER["Order Status Lookup Flow (ORDER_STATUS + order_status_lookup)"]
            P_ORD["AgentFlow_OrderStatusLookup.process.RPA.Workflow v1.0.2 (Serverless)"]
        end

        subgraph FLOW_GEN["General Ticket Processing Flow (All Other Actions)"]
            P_GEN["AgentFlow_TicketProcessor v1.0.0 (Serverless)"]
        end

        PROV -->|"Dynamic Route: ORDER_STATUS + order_status_lookup"| P_ORD
        PROV -->|"Dynamic Route: GENERAL_ENQUIRY / REFUND_REQUEST / Others"| P_GEN
    end

    subgraph PLANNED["Planned / Optional Stubs (Not Production Active)"]
        MSG["Messaging Delivery (Default: UnconfiguredMessagingProvider; Webhook stub)"]
        CLOUD["Production Cloud Hosting & Live Carrier/ERP APIs (Planned)"]
    end

    CP -->|"Vite Proxy /api/*"| API
    AD -->|"Vite Proxy /api/*"| API
    TSVC -->|"Approved Only + Atomic Claim"| PROV
    P_ORD -->|"OutputArguments -> JSON"| ONORM
    P_GEN -->|"OutputArguments -> JSON"| ONORM
    MOCK -.->|"Test Order Catalog Reference"| P_ORD
    TSVC -.->|"Approved Response Status"| MSG
    MOCK -.->|"Future Live Integration"| CLOUD
```

---

## 1. Frontend Architecture (`frontend/`)

- **Stack:** React 18, TypeScript, Vite 5, Tailwind CSS, Lucide icons (`frontend/src/`).
- **Separate Role Entry Points (`frontend/src/App.tsx`):**
  - Unauthenticated users render `AuthPage` (`login` / `register` + local demo account helpers).
  - After authentication via `AuthContext`, `AppContent` routes strictly by user role:
    - **Customer Portal (`CustomerPortal.tsx`):** Provides `SupportChat` (`AI Support Concierge`), `CreateTicketModal`, and read-only ticket tracking (`My Tickets`) with a 4-stage stepper (`OPEN` -> `PENDING_APPROVAL` -> `IN_PROGRESS` -> `RESOLVED`). Unapproved AI drafts (`is_ai_draft = true`) are hidden from customers.
    - **Admin Dashboard (`AdminDashboard.tsx`):** Provides `Operations Overview` (interactive KPI cards via `StatCard`, priority/category breakdowns, recent activity, live UiPath Orchestrator health) and `Ticket & Approval Queue` (quick filter chips, 7-section ticket inspector, human approval controls, UiPath process dispatch & sync, `Order Status Lookup Result` card, execution history, and audit history).
- **API Communication (`frontend/src/lib/api.ts`):** Typed REST client targeting `/api` (proxied by Vite to `http://127.0.0.1:8000` in development). All UiPath credentials and tokens remain strictly server-side.
- **Active Job Polling:** When an inspected ticket is `QUEUED` or `RUNNING`, `AdminDashboard` runs bounded 5-second polling (up to 24 cycles) against `POST /api/admin/tickets/{id}/execution/sync`.

---

## 2. Backend Architecture (`backend/`)

- **Application Entry (`backend/app/main.py`):** `create_app()` wires `Settings` (`app/core/config.py`), repository (`SqliteRepository` or `SupabaseRepository`), `AISupportEngine`, `MessagingProvider`, `ExternalExecutionProvider`, and `UiPathOrchestratorProvider`.
- **API Routers (`backend/app/api/routes/`):**
  - `health.py`: `GET /api/health`
  - `auth.py`: `/api/auth/register`, `/api/auth/login`, `/api/auth/me`
  - `tickets.py`: `POST /api/chat/assist`, `POST /api/tickets`, `GET /api/tickets`, `GET /api/tickets/{id}`, `POST /api/tickets/{id}/messages`
  - `admin.py`: `/api/admin/metrics`, `/api/admin/tickets`, `PATCH /api/admin/tickets/{id}`, `/approve`, `/reject`, `/execute`, `/execution/cancel`, `/execution/sync`, `/execution/jobs`, `/audits`, `/integrations/uipath/health`, `/integrations/uipath/processes`, `/integrations/uipath/jobs/{job_id}`, `/orders`, `/orders/{order_reference}`
- **Schemas (`backend/app/models/schemas.py`):** Pydantic v2 validation models including `CreateTicketRequest`, `ChatAssistRequest`, `TicketDetail`, `ExecutionJobOut`, `OrderLookupResultOut`, `MockOrderOut`, and `UiPathConnectionStatusOut`.

---

## 3. AI Provider Abstraction, Classification & Order-Reference Extraction

- **Provider Contract (`backend/app/services/ai/base.py`):** `AIProvider` interface implemented by:
  - `HeuristicAIProvider` (`heuristic_provider.py`): Zero-dependency deterministic classifier across `ORDER_STATUS`, `REFUND_REQUEST`, `PRODUCT_QUESTION`, `TECHNICAL_ISSUE`, and `GENERAL_ENQUIRY` with weighted keyword scoring and priority assignment (`LOW`, `MEDIUM`, `HIGH`).
  - `OpenAICompatibleAIProvider` (`openai_compatible_provider.py`): JSON-structured adapter for any OpenAI-compatible `/chat/completions` endpoint when `AI_PROVIDER=openai_compatible`.
- **Deterministic Policy Guardrails (`backend/app/services/ai/engine.py`):**
  - Enforces `requires_human_approval = True` on `REFUND_REQUEST`, `ORDER_STATUS`, and regex-matched sensitive topics (refunds, financial adjustments, disputes/chargebacks, security breaches, legal/GDPR/compliance, PII).
  - Escalates security/legal/critical keywords to `HIGH` priority.
  - Strips unsupported external action claims (e.g., claiming a refund was processed or shipment verified prior to execution) via `_UNSUPPORTED_CLAIM_PATTERNS`.
- **Order-Reference Extraction (`backend/app/core/order_reference.py` & `ticket_service.py`):**
  - Schema validators (`normalize_order_reference`) trim whitespace (collapsing blank values to `None`), enforce safe characters (`^[A-Za-z0-9][A-Za-z0-9_.-]{1,63}$`), and uppercase valid references.
  - When a ticket is classified as `ORDER_STATUS` and the explicit `order_reference` field is empty, `TicketService.create_ticket` runs `extract_order_reference` (`\bORD-\d+\b`, case-insensitive) against `description` then `subject` and normalizes it to uppercase (e.g., `ord-88109` -> `ORD-88109`).
  - Explicit user-provided references take priority; if no reference exists, `order_reference` stays `None` and `order_status_lookup` dispatch is rejected (`400 ORDER_REFERENCE_REQUIRED`).

---

## 4. Human-in-the-Loop Approval Governance

- **Approval States:** `NOT_REQUIRED`, `PENDING`, `APPROVED`, `REJECTED`.
- **Execution Gate (`TicketService.execute_ticket_automation`):** External automation dispatch is blocked (`400 APPROVAL_REQUIRED`) unless `ticket.approval_status == APPROVED`.
- **Draft Preservation:** The original `suggested_response` is stored immutably alongside `approved_response`; admin edits, approvals, and rejections are recorded in append-only `approval_audit_logs`.
- **Resolution Safeguard:** Approving an AI draft or completing a UiPath job **never** automatically sets `ticket.status = RESOLVED`; explicit `resolution_confirmed = True` by staff is mandatory.

---

## 5. UiPath Orchestrator Integration & Serverless Execution Flows

Implemented in `backend/app/services/integrations/uipath_provider.py` behind `ExternalExecutionProvider`:

- **Authentication:** OAuth 2.0 `client_credentials` POST to `<UIPATH_BASE_URL>/<org>/identity_/connect/token` with thread-safe token caching (`asyncio.Lock`) and automatic single-retry refresh on HTTP `401`. Secrets stay strictly in backend memory/env.
- **Process Discovery & Routing:**
  - `list_processes()` queries `GET /odata/Releases` scoped to `X-UIPATH-OrganizationUnitId: <UIPATH_FOLDER_KEY>` (`Shared`).
  - `resolve_target_process_name()` and `find_release_by_process_name()` rank live releases deterministically by match tier (`Name` exact > `ProcessKey` exact > prefix), semantic `ProcessVersion` descending, and release `Id` descending (no hardcoded `ReleaseKey`s):
    1. **Order Status Lookup Flow (`ORDER_STATUS` + `action="order_status_lookup"`):** Routes to `AgentFlow_OrderStatusLookup.process.RPA.Workflow` (`v1.0.2`).
    2. **General Ticket Processing Flow (All Other Categories / Actions):** Routes to `AgentFlow_TicketProcessor` (`v1.0.0`).
  - Cross-process mismatches (e.g., manually supplying `AgentFlow_TicketProcessor` or superseded `v1.0.1` for `order_status_lookup`) fail cleanly before `StartJobs`.
- **Serverless Job Execution (`StartJobs`, `Jobs(Id)`, `StopJob`):**
  - Dispatches via `POST Jobs/UiPath.Server.Configuration.OData.StartJobs` using `Strategy: "ModernJobsCount"`, `JobsCount: 1`, and `RuntimeType: "Serverless"` (configured via `UIPATH_RUNTIME_TYPE`).
  - Passes standard input contract: `in_ticketId`, `in_ticketNumber`, `in_category`, `in_action`, `in_orderReference`, `in_approvedByEmail`.
  - Atomic concurrency slot claim (`claim_ticket_execution`) prevents duplicate dispatches (`409 Conflict`) while `QUEUED`, `RUNNING`, or `SUCCEEDED`. Retries after `FAILED`/`CANCELLED` require explicit `allow_retry=true`.
- **Execution Output Normalization (`backend/app/core/output_normalization.py`):**
  - Unwraps doubly-quoted/nested JSON output values returned by UiPath (e.g., `"\"COMPLETED\""` -> `"COMPLETED"`) safely on ingestion (`get_job_status`), DB persistence, and read (`ExecutionJobOut`).
  - Parses `out_referenceId`, `out_orderStatus`, `out_trackingNumber`, `out_estimatedDelivery`, and `out_summary` into typed `OrderLookupResultOut` (`FOUND`, `NOT_FOUND`, `MISSING_REFERENCE`, `MALFORMED`), leaving non-lookup `v1.0.0` job outputs untouched.

---

## 6. Persistence Layer (`backend/app/repositories/` & `supabase/migrations/`)

Defined by `Repository` ABC (`base.py`):
- **Default Local Mode (`STORAGE_MODE=local`):** `SqliteRepository` (`sqlite_repo.py`) backed by SQLite with normalized tables:
  - `profiles`, `tickets`, `ticket_seq`, `ticket_messages`, `ticket_history`, `approval_audit_logs`, and append-only `execution_jobs` (tracking `attempt_number`, `external_job_id`, `external_job_key`, `release_key`, `process_name`, `status`, timestamps, normalized `output_arguments`, and sanitized `error_details`).
- **Optional Supabase Mode (`STORAGE_MODE=supabase`):** `SupabaseRepository` (`supabase_repo.py`) communicating over PostgREST using schema migrations `001_initial_schema.sql` through `005_execution_jobs.sql` in `supabase/migrations/`.

---

## 7. Implemented Features vs. Planned Integrations

| Capability | Status | Current Implementation Notes |
| --- | --- | --- |
| Customer Portal & Admin Dashboard (`React + Vite`) | **Implemented** | Role-separated UI entry points, responsive layout, interactive KPIs, approval queue, order lookup result card, and execution history |
| AI Triage, Policy Guardrails & Order Extraction | **Implemented** | `HeuristicAIProvider` (default) + `OpenAICompatibleAIProvider` adapter + `order_reference.py` |
| Human-in-the-Loop Approval & Audit History | **Implemented** | Mandatory approval before execution, dual drafts, manual resolution confirmation, immutable audit tables |
| UiPath Orchestrator OAuth + Serverless Execution | **Implemented** | Real OAuth 2.0 `client_credentials`, `Shared` folder discovery, `Serverless` `StartJobs`, status sync, and `StopJob` cancellation |
| Separate Routing (`v1.0.2` Lookup vs `v1.0.0` Processor) | **Implemented** | Deterministic version-ranked routing between `AgentFlow_OrderStatusLookup.process.RPA.Workflow` and `AgentFlow_TicketProcessor` |
| Persistence (`SQLite` local & `Supabase` adapter + SQL migrations) | **Implemented** | Local SQLite active by default; Supabase repository + migrations `001`–`005` ready for Supabase projects |
| Mock Order Data Catalog | **Implemented (Dev/Demo Data)** | 6 test orders in `backend/app/data/mock_orders.json` + read-only `/api/admin/orders` reference endpoints |
| Outbound Customer Messaging (Email / SMS / Slack) | **Planned / Optional Stub** | Defaults to `UnconfiguredMessagingProvider` (`APPROVED_NOT_SENT`); `WebhookMessagingProvider` exists as a generic HTTP webhook hook |
| Live Carrier / ERP API & Production Cloud Deployment | **Planned** | Not yet deployed to production cloud hosting or connected to live carrier/ERP order APIs |
