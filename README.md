# AgentFlow AI

**AgentFlow AI** is an enterprise customer support automation platform combining AI triage, human-in-the-loop approval guardrails, duplicate-safe ticket management, and audit-ready workflows.

---

## Architecture Overview

```text
├── frontend/                   # React + TypeScript + Vite + Tailwind CSS
│   ├── src/components/auth/    # Registration & Login portal (Local or Supabase Auth)
│   ├── src/components/customer/# AI Support Chat, Ticket Creation, Status Tracking
│   ├── src/components/admin/   # Operations KPIs, Priority Charts, Approval Queue
│   └── src/lib/                # Typed API client & Supabase JS client
├── backend/                    # Python + FastAPI
│   ├── app/api/routes/         # Health, Auth, Customer Tickets/Chat, Admin Ops
│   ├── app/core/               # Env-driven Settings, Security/JWT, Error Handlers
│   ├── app/models/             # Pydantic v2 domain schemas & enums
│   ├── app/repositories/       # Repository abstraction (Local SQLite & Supabase PostgREST)
│   ├── app/services/ai/        # Provider-independent AI Support Engine + Guardrails
│   └── tests/                  # Pytest unit & API integration tests
├── supabase/
│   └── migrations/             # PostgreSQL schema, triggers, sequences & RLS policies
├── .env.example                # Environment variable template
└── README.md
```

---

## Core Modules Implemented

1. **Customer Portal**
   - Registration and login interface (`AUTH_MODE=local` or `AUTH_MODE=supabase`)
   - Conversational **AI Support Chat** with automatic category/priority triage and ticket creation
   - Structured **Ticket Creation** modal with duplicate detection (`409 Conflict` linking back to existing active tickets)
   - **Ticket History & Status Tracking** with visual progress stepper, conversation thread, and audit history

2. **Admin Operations Dashboard**
   - KPI overview: Total, Open, Pending Approval, In Progress, Resolved, High Priority counts
   - Priority distribution and Category breakdown analytics
   - Recent Customer & System Activity feed
   - **Ticket Management & Human Approval Queue**: inspect AI reasoning and confidence, edit/approve/reject sensitive AI drafts before customer delivery, update status/priority, post internal staff notes

3. **Provider-Independent AI Support Engine**
   - Strictly isolated on the backend (`backend/app/services/ai/`)
   - Classifies requests into `ORDER_STATUS`, `REFUND_REQUEST`, `PRODUCT_QUESTION`, `TECHNICAL_ISSUE`, `GENERAL_ENQUIRY`
   - Assigns `LOW`, `MEDIUM`, or `HIGH` priority
   - Generates tailored draft responses
   - Enforces deterministic policy guardrails flagging sensitive requests (refunds, disputes, legal/compliance, security incidents, high-value claims) for human approval
   - Supports `heuristic` (zero-dependency deterministic engine) or `openai_compatible` (any OpenAI-compatible Chat Completions endpoint via `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`)

4. **Ticket Management & Audit Trail**
   - Sequential unique ticket IDs (`AF-YYYY-NNNNN`) + UUID primary keys
   - Deduplication fingerprint (`dedup_fingerprint`) preventing accidental duplicate tickets within 24 hours
   - Immutable `ticket_history` audit log for every creation, AI classification, status change, approval, and message

---

## Quick Start (Local Development)

### 1. Environment Configuration
Copy `.env.example` to `.env` in the repository root:

```bash
cp .env.example .env
```

By default, `.env.example` is configured with `STORAGE_MODE=local`, `AUTH_MODE=local`, and `AI_PROVIDER=heuristic` so you can run and evaluate the full stack immediately without external credentials.

### 2. Run the Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Backend API docs will be available at `http://localhost:8000/docs` and health check at `http://localhost:8000/api/health`.

### 3. Run the Frontend (Vite + React)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api/*` requests to `http://127.0.0.1:8000`.

### Local Dev Demo Accounts (only created in `STORAGE_MODE=local`)
- **Admin Operations**: `admin@agentflow.local` / `AdminPass123!`
- **Customer Portal**: `customer@acme.example` / `CustomerPass123!`

---

## Connecting Supabase (PostgreSQL + Supabase Auth)

1. Create a Supabase project and run the SQL migrations in order via the Supabase SQL Editor or CLI:
   - `supabase/migrations/001_initial_schema.sql`
   - `supabase/migrations/002_rls_policies.sql`
2. Update `.env` (and `frontend/.env` for `VITE_*` variables):
   - Set `STORAGE_MODE=supabase` and `AUTH_MODE=supabase`
   - Set `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, and `SUPABASE_JWT_SECRET`
   - Set `VITE_AUTH_MODE=supabase`, `VITE_SUPABASE_URL`, and `VITE_SUPABASE_ANON_KEY`
3. Promote an admin user in `public.profiles` (`UPDATE public.profiles SET role = 'admin' WHERE email = '...';`).

---

## Verified UiPath Automation Cloud Integration

AgentFlow AI integrates directly with UiPath Automation Cloud Orchestrator (`OAuth 2.0 Client Credentials`, `Serverless` Cloud Robot runtime, and `ModernJobsCount` dispatch):

1. **Deployed UiPath Processes (`Shared` Folder)**
   - **UiPath Ticket Processor (`v1.0.0`)** — `AgentFlow_TicketProcessor` for general support workflow execution (`dispatch_automation`).
   - **UiPath Order Status Lookup (`v1.0.2`)** — `AgentFlow_OrderStatusLookup.process.RPA.Workflow` routed dynamically for `ORDER_STATUS` tickets with action `order_status_lookup`.

2. **Governance & Human-in-the-Loop Safeguards**
   - Sensitive automation requests (`ORDER_STATUS`, `REFUND_REQUEST`, billing disputes, security/compliance incidents) always require explicit **human approval** (`PENDING_APPROVAL` -> `APPROVED`) before external UiPath execution can be dispatched.
   - `ORDER_STATUS` requests extract and normalize order references (e.g., `ORD-88109`) when omitted from the optional form field, reject dispatch if no reference is present, prevent duplicate active/succeeded dispatches, normalize UiPath JSON output arguments, and never auto-resolve tickets upon job completion.

3. **Verified Order Status Lookup Test (`ORD-88109`)**
   - **Input Contract (`StartJobs`):** `in_ticketId`, `in_ticketNumber`, `in_category`, `in_action` (`order_status_lookup`), `in_orderReference` (`ORD-88109`), `in_approvedByEmail`.
   - **Sample Mock Order Lookup Output (`ORD-88109`):**
     - **Order Status:** `In Transit`
     - **Tracking Number:** `1Z999AA10123456784`
     - **Estimated Delivery:** `2026-12-10`
     - **Structured Result (`out_*`):** `out_referenceId`, `out_orderStatus`, `out_trackingNumber`, `out_estimatedDelivery`, `out_summary`.

---

## Running Tests & Type Checks

### Backend Tests (`pytest`)
```powershell
cd backend
.\.venv\Scripts\pytest.exe tests -v
```

### Frontend Type Check & Production Build
```powershell
npm --prefix frontend run build
```
