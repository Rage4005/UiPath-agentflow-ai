# AgentFlow AI

**AgentFlow AI** is an enterprise customer support automation platform combining AI-powered ticket triage, human-in-the-loop approval governance, immutable audit logging, and real **UiPath Automation Cloud Orchestrator** job execution.

Built as a full-stack application with separate **Customer Portal** and **Admin Operations Dashboard** workspaces, AgentFlow AI guarantees that sensitive customer requests (such as order-status lookups, refunds, billing disputes, and security incidents) never trigger external automation or customer responses without explicit human authorization.

---

## Key Features & Capabilities

- **Role-Separated Workspaces:** Dedicated Customer Portal (`CustomerPortal`) for conversational support chat and ticket tracking, plus an Admin Console (`AdminDashboard`) for operations KPIs, human approvals, and RPA monitoring.
- **Provider-Independent AI Support Engine:** Modular `AIProvider` interface supporting a zero-dependency local `HeuristicAIProvider` and an `OpenAICompatibleAIProvider` adapter, protected by deterministic policy guardrails and an unsupported-claim sanitizer.
- **Automatic Order-Reference Extraction & Normalization:** Extracts `ORD-<digits>` references case-insensitively from customer messages when omitted from form fields, normalizes explicit inputs to uppercase (e.g., `ord-88109` -> `ORD-88109`), and blocks lookup dispatch if no reference is provided.
- **Human-in-the-Loop Governance:** Preserves original AI drafts separately from edited admin responses, logs immutable approval/rejection audits (`approval_audit_logs`), blocks execution until `APPROVED`, and prevents automatic ticket resolution (`RESOLVED`) without explicit staff confirmation.
- **Real UiPath Cloud Serverless Integration:** Authenticates via OAuth 2.0 `client_credentials`, discovers folder releases dynamically (`Shared`), routes `ORDER_STATUS` (`order_status_lookup`) separately from general ticket automation (`AgentFlow_TicketProcessor`), normalizes escaped JSON outputs, tracks queued/running/succeeded/failed/cancelled attempts, and supports `StopJob` cancellation and controlled retries.
- **Structured Order Lookup Presentation:** Parses UiPath output contracts (`out_referenceId`, `out_orderStatus`, `out_trackingNumber`, `out_estimatedDelivery`, `out_summary`) into a dedicated **Order Status Lookup Result** card with copyable tracking numbers and malformed-output diagnostics.

---

## Technology Stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | React 18, TypeScript, Vite 5, Tailwind CSS, Lucide Icons |
| **Backend** | Python 3.13, FastAPI, Pydantic v2, Uvicorn, HTTPX, PyJWT |
| **Database** | SQLite (default local dev/testing via `SqliteRepository`), optional Supabase PostgreSQL + PostgREST + RLS (`migrations/001`–`005`) |
| **Automation Engine** | UiPath Automation Cloud Orchestrator REST/OData API, OAuth 2.0 Client Credentials, Cloud Robot - Serverless |
| **Testing & Tooling** | Pytest (`fastapi.testclient`, `httpx.MockTransport`), `tsc` (`--noEmit`), Vite production bundler |

---

## System Architecture

Diagram source: [`docs/architecture.mmd`](docs/architecture.mmd) · Full technical breakdown: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)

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

## Customer & Admin Workflows

### Customer Workflow (`CustomerPortal`)
1. Customer authenticates and opens **AI Support Chat** (`SupportChat`) or **New Ticket** (`CreateTicketModal`).
2. Customer asks a question such as `"Where is my order ORD-88109?"`.
3. AgentFlow deduplicates active similar requests (within 24 hours), runs AI triage, classifies `ORDER_STATUS`, extracts and uppercases `ORD-88109`, and places the ticket into `PENDING_APPROVAL`.
4. Unapproved AI drafts stay hidden from the customer while the **My Tickets** progress stepper pauses at **Specialist Review**.

### Admin Workflow (`AdminDashboard`)
1. Staff logs in to **Operations Overview** to inspect real KPI counts, priority/category breakdowns, recent activity, and live **UiPath Orchestrator Health**.
2. From the filterable **Ticket & Approval Queue**, the admin selects a pending ticket, reviews AI reasoning and the preserved original AI draft, and clicks **Approve & Send** (or edits the draft / rejects it).
3. In **External Execution Status**, the admin dispatches the approved job to the dynamically routed UiPath process (`AgentFlow_OrderStatusLookup.process.RPA.Workflow v1.0.2` for order lookup, or `AgentFlow_TicketProcessor v1.0.0` for general automation).
4. AgentFlow polls/syncs `Jobs(Id)`, normalizes `OutputArguments`, renders **Order Status Lookup Result** and **Execution History**, preserves all audit entries, and keeps the ticket `IN_PROGRESS` until manually verified and resolved.

---

## UiPath Orchestrator Integration & Workflow Versions

| Process / Release Name | Version | Orchestrator Folder | Runtime | Routing Trigger |
| --- | --- | --- | --- | --- |
| `AgentFlow_OrderStatusLookup.process.RPA.Workflow` | `1.0.2` | `Shared` | Cloud Robot - Serverless | `category = ORDER_STATUS` and `action = order_status_lookup` |
| `AgentFlow_TicketProcessor` | `1.0.0` | `Shared` | Cloud Robot - Serverless | All other ticket categories / automation actions (`dispatch_automation`, etc.) |

- **Input Contract (`StartJobs` `InputArguments`):** `in_ticketId`, `in_ticketNumber`, `in_category`, `in_action`, `in_orderReference`, `in_approvedByEmail`.
- **Order Lookup Output Contract:** `out_referenceId`, `out_orderStatus`, `out_trackingNumber`, `out_estimatedDelivery`, `out_summary`.
- **Verified Mock Order Sample (`ORD-88109` in [`backend/app/data/mock_orders.json`](backend/app/data/mock_orders.json)):** `In Transit`, tracking `1Z999AA10123456784`, estimated delivery `2026-12-10`.
- **Recorded `v1.0.2` Execution Reference:** Prior verified Orchestrator Serverless run **Job `767362083`** (`AgentFlow_OrderStatusLookup.process.RPA.Workflow v1.0.2`, ReleaseKey `3d800c3f-85e6-4203-9b13-302463392219`) for ticket `AF-2026-10008` (`ORD-88109`) completed `SUCCEEDED` (`2026-12-07T11:46:27Z`), returning `In Transit`, tracking `1Z999AA10123456784`, and estimated delivery `2026-12-10` while keeping the ticket `IN_PROGRESS`.

> See [`uipath-workflows/README.md`](uipath-workflows/README.md) for detailed contract tables and Studio Web export backup status.

---

## Human-in-the-Loop Governance & Safety Controls

- **Mandatory Approval Gate:** `ORDER_STATUS`, `REFUND_REQUEST`, and guardrail-matched topics (financial adjustments, billing disputes, security/breach, legal/compliance, PII) require explicit `APPROVED` status before automation dispatch (`400 APPROVAL_REQUIRED` otherwise).
- **Claim Sanitization:** `AISupportEngine` strips unverified action claims (e.g., premature refund or shipment confirmation) from AI-generated drafts.
- **Dual-Draft & Audit Preservation:** Original AI drafts (`suggested_response`), edited responses (`approved_response`), approval/rejection decisions (`approval_audit_logs`), and event logs (`ticket_history`) are preserved immutably.
- **Atomic Duplicate-Submission Protection:** `claim_ticket_execution` blocks concurrent or repeat dispatches (`409 Conflict`) while execution is `QUEUED`, `RUNNING`, or `SUCCEEDED`. Retries after `FAILED` or `CANCELLED` require explicit `allow_retry=true`.
- **No Auto-Resolution:** Job completion never transitions `ticket.status` to `RESOLVED`; explicit `resolution_confirmed=true` from staff is required.

---

## Verified Test & Build Results

All automated checks pass on the current codebase (using isolated `tmp_path` SQLite databases and mocked Orchestrator `httpx.MockTransport` responses):

- **Backend Test Suite (`backend\.venv\Scripts\pytest.exe tests -v`):** **35 passed** (1 warning), covering:
  - AI classification, guardrails, and claim sanitization (`test_ai_engine.py`)
  - Auth, deduplication, and approval workflow (`test_api_workflow.py`)
  - Rejection audits, resolution confirmation, and failure reporting (`test_governance_and_safety.py`)
  - OAuth caching/401 refresh, Shared folder discovery, `Serverless` payload, `StopJob`, atomic concurrency, output normalization, and `QUEUED -> RUNNING -> FAILED -> RETRY -> SUCCEEDED` sync (`test_uipath_orchestrator.py`)
  - Order-reference extraction/normalization, `v1.0.2` vs `v1.0.0` dynamic routing, valid/unknown (`ORD-00000`)/missing/lowercase/whitespace references, malformed outputs, and general-enquiry compatibility (`test_order_status_lookup.py`)
- **Frontend TypeScript Check & Production Build (`npm --prefix frontend run build` -> `tsc && vite build`):** **Passed** (`1632 modules transformed`, bundle emitted to `frontend/dist/`).

---

## Installation & Local Development

### 1. Configure Environment
Copy the template file and adjust values as needed (never commit `.env` files or secrets):

```powershell
Copy-Item .env.example .env
```

Default `.env.example` settings (`STORAGE_MODE=local`, `AUTH_MODE=local`, `AI_PROVIDER=heuristic`) run the full platform locally using SQLite without external dependencies. To connect UiPath Orchestrator, set `EXECUTION_PROVIDER=uipath` along with your `UIPATH_ORGANIZATION_NAME`, `UIPATH_TENANT_NAME`, `UIPATH_CLIENT_ID`, `UIPATH_CLIENT_SECRET`, `UIPATH_FOLDER_KEY`, `UIPATH_SCOPE`, and `UIPATH_RUNTIME_TYPE=Serverless` in `backend/.env`.

### 2. Start the Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

- Health Check: `http://127.0.0.1:8000/api/health`
- Interactive OpenAPI Docs: `http://127.0.0.1:8000/docs`

### 3. Start the Frontend (React + Vite)

```powershell
cd frontend
npm install
npm run dev
```

- Web App: `http://localhost:5173` (Vite proxies `/api/*` to `http://127.0.0.1:8000`).
- **Local Dev Demo Sign-In:** When `AUTH_MODE=local`, the Sign In page (`AuthPage`) provides one-click **Local Dev Demo Accounts** quick-fill buttons for **Customer Portal** (`customer@acme.example`) and **Admin Console** (`admin@agentflow.local`).

### 4. Optional: Supabase Mode (`STORAGE_MODE=supabase`, `AUTH_MODE=supabase`)
Run the SQL migrations in [`supabase/migrations/`](supabase/migrations/001_initial_schema.sql) in order (`001_initial_schema.sql` through `005_execution_jobs.sql`), then configure `SUPABASE_*` and `VITE_SUPABASE_*` variables from [`.env.example`](.env.example).

### 5. Run Checks Locally

```powershell
# Backend tests
cd backend
.\.venv\Scripts\pytest.exe tests -v

# Frontend TypeScript check + production build
npm --prefix frontend run build
```

---

## Documentation & Demo Links

- **End-to-End Demo Guide:** [`docs/AGENTFLOW_DEMO.md`](docs/AGENTFLOW_DEMO.md) — Complete 9-step walkthrough (`ORD-88109`), approval/live-UiPath boundaries, and screenshot capture list.
- **Technical Architecture:** [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) & [`docs/architecture.mmd`](docs/architecture.mmd) — Detailed component, API, governance, and persistence documentation.
- **UiPath Workflows Backup Folder:** [`uipath-workflows/README.md`](uipath-workflows/README.md) — Currently **documented only**; Orchestrator release metadata and I/O contracts are recorded while Studio Web `.xaml` / `project.json` exports are still pending manual export.

---

## Screenshots *(Placeholders)*

No screenshots are committed in the repository yet. Capture images following the checklist in [`docs/AGENTFLOW_DEMO.md`](docs/AGENTFLOW_DEMO.md):

- `[Placeholder: Customer AI Support Chat & Order Triage — docs/screenshots/02-customer-chat-order-triage.png]`
- `[Placeholder: Admin Operations Overview & UiPath Health — docs/screenshots/04-admin-overview-and-approval-queue.png]`
- `[Placeholder: Admin Order Status Lookup Result & Execution History — docs/screenshots/07-admin-order-lookup-result-succeeded.png]`
- `[Placeholder: Immutable Approval Audits & Event Timeline — docs/screenshots/08-admin-audit-history-and-in-progress.png]`

---

## Implemented vs. Planned Features

| Area | Status | Notes |
| --- | --- | --- |
| Customer Portal, AI Chat & Ticket Tracking | **Implemented** | Role-isolated UI, duplicate detection, progress stepper |
| Admin Dashboard, Approval Queue & Order Lookup Panel | **Implemented** | Responsive layout, quick filter chips, color-coded execution history, copyable tracking number |
| AI Triage, Policy Guardrails & Reference Extraction | **Implemented** | `HeuristicAIProvider` + `OpenAICompatibleAIProvider` + `order_reference.py` |
| UiPath OAuth 2.0 + Serverless Execution & Routing | **Implemented** | `AgentFlow_OrderStatusLookup.process.RPA.Workflow v1.0.2` & `AgentFlow_TicketProcessor v1.0.0` |
| SQLite Local Persistence & Supabase Migrations | **Implemented** | `SqliteRepository` active default; `SupabaseRepository` + migrations `001`–`005` ready |
| Order Data Source (`ORD-88109` + 5 Test Orders) | **Mock / Demo Data** | Local JSON catalog (`backend/app/data/mock_orders.json`) |
| Outbound Messaging Delivery (Email / Slack / SMS) | **Planned / Optional Stub** | Defaults to `UnconfiguredMessagingProvider`; webhook hook available (`WebhookMessagingProvider`) |
| Production Cloud Hosting & Live Carrier/ERP APIs | **Planned** | Not yet deployed to cloud infrastructure or connected to live carrier APIs |

---

## Future Roadmap

1. **UiPath Studio Web Source Backups:** Export `Main.xaml`, `project.json`, and `.nupkg` archives for both workflows into [`uipath-workflows/`](uipath-workflows/README.md).
2. **Live Order & Carrier Integrations:** Replace mock order lookup data with authenticated ERP / carrier tracking APIs.
3. **Production Outbound Messaging:** Connect email/Slack/ticketing notification adapters for customer updates once responses are approved.
4. **Cloud Deployment & CI/CD:** Containerize FastAPI + Vite assets, add GitHub Actions test gates, and deploy against managed PostgreSQL/Supabase.
