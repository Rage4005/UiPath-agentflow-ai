# AgentFlow AI — End-to-End Demo Guide (`ORDER_STATUS` + UiPath Automation)

This repeatable demonstration showcases **AgentFlow AI** triaging a customer order-status request, enforcing human-in-the-loop governance, dispatching a real **UiPath Automation Cloud Serverless** workflow (`AgentFlow_OrderStatusLookup.process.RPA.Workflow v1.0.2`), and displaying structured tracking results alongside immutable audit history.

> [!NOTE]
> **Security & Governance Boundaries During Demo**
> - Steps **1–5** and **6a** run locally against AgentFlow AI without contacting UiPath job execution.
> - Step **6** requires **explicit human admin approval** (`Approve & Send`) before dispatch controls unlock.
> - Steps **7–8** trigger a **live UiPath Orchestrator job** when clicked in the Admin Dashboard (`Dispatch Order Status Lookup`). Do not click Dispatch during offline rehearsals unless you intend to start a real Serverless robot job.

---

## Verified Demo Prerequisites

Before starting the walkthrough, confirm the following services and data are active:

1. **Backend API (`http://127.0.0.1:8000`):**
   - `GET /api/health` returns `status: "ok"`, `database_connected: true`, `uipath_integration: "configured"`.
2. **Frontend Web App (`http://localhost:5173`):**
   - Vite dev server running and proxying `/api/*` to `http://127.0.0.1:8000`.
3. **UiPath Orchestrator (`Shared` Folder):**
   - Verified via Admin **Operations Overview -> UiPath Orchestrator Health -> Verify**:
     - OAuth Authentication: `Authenticated`
     - Orchestrator: `Connected`
     - Discovered Processes include:
       - `AgentFlow_TicketProcessor` (`v1.0.0`)
       - `AgentFlow_OrderStatusLookup.process.RPA.Workflow` (`v1.0.2`)
4. **Demo Accounts (Local Auth Mode — clickable quick-fill buttons on Sign In screen):**
   - **Customer Portal:** `customer@acme.example` (`Marcus Sterling`)
   - **Admin Console:** `admin@agentflow.local` (`Elena Vance`)
5. **Verified Mock Order (`ORD-88109` in `backend/app/data/mock_orders.json`):**
   - Customer: `Marcus Sterling`
   - Order Status: `In Transit`
   - Tracking Number: `1Z999AA10123456784`
   - Estimated Delivery: `2026-12-10`

> [!TIP]
> **Re-running the Demo Multiple Times:** AgentFlow deduplicates matching tickets from the same customer within 24 hours. If you run this demo multiple times on the same day, either vary the customer question wording slightly (e.g., `"Could you check delivery tracking for ORD-88109?"`) or submit via **New Ticket -> Create Separate Ticket Anyway**.

---

## Step-by-Step Demo Walkthrough

### Step 1 — Customer Logs Into the Customer Portal *(Local Only)*
1. Open `http://localhost:5173` in a browser.
2. Under **Local Dev Demo Accounts**, click **Customer Portal** (`customer@acme.example`) to auto-fill credentials, then click **Sign In to Workspace**.
3. Confirm you land on **Customer Support Chat** (`AI Support Concierge`).

- **Screenshot #1 (`01-customer-login-and-chat.png`):** Capture the Customer Portal landing view showing the AI Support Concierge composer.

---

### Step 2 — Customer Asks About `ORD-88109` *(Local Only)*
1. Leave the optional **Order Ref (optional)** box **blank** (to demonstrate automatic reference extraction from natural language).
2. Enter the exact prompt in the chat box:
   ```text
   Where is my order ORD-88109?
   ```
3. Click **Send**.

---

### Steps 3, 4 & 5 — Automatic `ORDER_STATUS` Classification, Extraction & `PENDING_APPROVAL` *(Local Only)*
Inspect the AI Support Concierge reply card and click **View Ticket** (or open **My Tickets**) to confirm:
- **Category Badge:** `Order Status` (`ORDER_STATUS`)
- **Normalized Order Reference:** `ORD-88109` (automatically extracted from the customer message and stored on the ticket even though the optional field was omitted)
- **Status & Governance Gate:** Ticket status is `Pending Approval` (`PENDING_APPROVAL`) with badge **Human Approval Required**
- **Progress Stepper:** Positioned at **Specialist Review**
- **Safety Check:** The customer sees no unverified shipment claims and no fabricated tracking number; only an acknowledgement that the request is queued for specialist review.

- **Screenshot #2 (`02-customer-chat-order-triage.png`):** Capture the chat reply card displaying `Order Status`, `Human Approval Required`, and the linked `AF-YYYY-NNNNN` ticket chip.
- **Screenshot #3 (`03-customer-ticket-pending-approval.png`):** Capture the Customer **My Tickets** view showing `ORD-88109` saved and the stepper paused at **Specialist Review**.

---

### Step 6 — Admin Reviews and Approves the Request *(Requires Explicit Human Admin Approval)*
1. Click **Sign out** in the bottom-left sidebar, select **Admin Console** (`admin@agentflow.local`), and click **Sign In to Workspace**.
2. On **Operations Overview**:
   - Inspect the interactive KPI cards (**Total Tickets**, **Open Queue**, **Pending Approval**, **Resolved & Closed**) and **UiPath Orchestrator Health** (`Authenticated` / `Connected` / `Shared`).
   - Click the highlighted **Pending Approval** KPI card (or **Approval Queue** quick-filter chip) to open the filtered queue.
3. Click the newly created `AF-YYYY-NNNNN` (`ORD-88109`) ticket card (highlighted with a violet approval accent).
4. Review Sections **1–4** in the Ticket Inspector:
   - **Section 1 (Customer Information):** `Order Reference` shows `ORD-88109`.
   - **Section 2 (AI Triage Analysis):** Category `ORDER_STATUS`, Policy Guardrail notice explaining why human approval is required.
   - **Section 3 (AI-Generated Response):** Preserved read-only original draft.
   - **Section 4 (Human Approval & Governance Controls):** Click **Approve & Send** (leaving **Resolution Confirmation** unchecked so the ticket stays open until work is verified).
5. Confirm:
   - `approval_status` updates to `Approved`, `status` becomes `In Progress`, and **Section 5 (External Execution Status)** shows `Approved (Not Executed)` — UiPath does **not** run automatically on approval.

- **Screenshot #4 (`04-admin-overview-and-approval-queue.png`):** Capture Operations Overview showing real KPI counts and UiPath Orchestrator Health (`Shared`, 3 discovered processes).
- **Screenshot #5 (`05-admin-ticket-approved-ready-for-uipath.png`):** Capture the Ticket Inspector after clicking **Approve & Send**, showing `Approved`, `ORD-88109`, original draft preserved, and **Dispatch Order Status Lookup** enabled.

---

### Step 7 — Admin Dispatches the UiPath Order Status Lookup Workflow *(Live UiPath Execution)*
> [!IMPORTANT]
> **Live UiPath Trigger:** Clicking **Dispatch Order Status Lookup** sends a real `StartJobs` call to UiPath Automation Cloud (`Serverless` Cloud Robot). Only click when connected and ready to run a live job.

1. In **Section 5 (External Execution Status)**, verify:
   - **Route:** `AgentFlow_OrderStatusLookup.process.RPA.Workflow`
   - **Target UiPath Process (`Shared`):** Auto-selected `AgentFlow_OrderStatusLookup.process.RPA.Workflow (v1.0.2)`
2. Click **Dispatch Order Status Lookup**.
3. Confirm AgentFlow passes:
   - `in_ticketId`
   - `in_ticketNumber`
   - `in_category`: `ORDER_STATUS`
   - `in_action`: `order_status_lookup`
   - `in_orderReference`: `ORD-88109`
   - `in_approvedByEmail`: `admin@agentflow.local`
4. Observe the execution badge transition to **Queued** (sky icon) and **Running** (spinning amber icon) in **Execution History** while bounded polling checks `GET /api/admin/tickets/{id}/execution/sync`.

- **Screenshot #6 (`06-admin-uipath-job-queued-running.png`):** Capture Section 5 showing the real Orchestrator `External Job ID`, `Queued`/`Running` badge, and live **Execution History** snapshot.

---

### Step 8 & Step 9 — UiPath Returns Result & AgentFlow Displays Output + Audit History *(Live UiPath Execution Complete)*
1. Once Orchestrator completes the job (`Successful`) — either automatically via bounded polling or by clicking **Sync UiPath Job Status** — verify **Section 5** updates to **Succeeded**:
   - **Order Status Lookup Result Card** (`Order Found` badge) displays:
     - **Reference ID:** `ORD-88109` (or ticket reference echoed by workflow)
     - **Order Status:** `In Transit`
     - **Tracking Number:** `1Z999AA10123456784` *(with one-click Copy button)*
     - **Estimated Delivery:** `2026-12-10`
     - **Summary:** Structured summary returned by UiPath
   - **Latest Job Output Arguments:** Normalized clean structured JSON (no escaped `\"` string artifacts).
   - **Execution History:** Distinct **Queued** -> **Running** -> **Succeeded** snapshots for `Attempt #1`, with `Started`, `Completed`, `Duration`, and `Job #...`.
2. **Verify Governance Invariant (No Auto-Resolve):**
   - Ticket `status` remains **`IN_PROGRESS`** (it is **never** marked `RESOLVED` automatically when a UiPath job succeeds).
3. Scroll to **Section 7 (Audit History)** and toggle both tabs:
   - **Approval Audits:** Immutable decision record (`APPROVED`, admin email, original AI draft).
   - **Event Timeline:** Chronological log (`CREATED`, `AI_CLASSIFIED` with `extracted_order_reference: ORD-88109`, `APPROVAL_REQUESTED`, `APPROVED`, `EXECUTION_DISPATCHED`, `EXECUTION_STATUS_SYNCED`).

- **Screenshot #7 (`07-admin-order-lookup-result-succeeded.png`):** Capture the completed **Order Status Lookup Result** card (`In Transit`, `1Z999AA10123456784`, `2026-12-10`), normalized JSON, and color-coded **Execution History**.
- **Screenshot #8 (`08-admin-audit-history-and-in-progress.png`):** Capture **Section 7 (Audit History)** and confirm the top ticket badge still reads `In Progress`.

---

## Expected Screenshot Checklist Summary

| Stage | Suggested Filename | Key Visual Proof to Capture |
| --- | --- | --- |
| 1 | `01-customer-login-and-chat.png` | Customer Portal chat composer |
| 2–3 | `02-customer-chat-order-triage.png` | `Order Status` badge, `Human Approval Required`, ticket link |
| 4–5 | `03-customer-ticket-pending-approval.png` | `ORD-88109` persisted, `Pending Approval` stepper |
| 6a | `04-admin-overview-and-approval-queue.png` | Overview KPI cards & UiPath `Shared` health (`v1.0.0`, `v1.0.2`) |
| 6b | `05-admin-ticket-approved-ready-for-uipath.png` | `Approved` state, original draft intact, `Dispatch Order Status Lookup` ready |
| 7 | `06-admin-uipath-job-queued-running.png` | Real External Job ID & `Queued`/`Running` execution snapshot |
| 8 | `07-admin-order-lookup-result-succeeded.png` | `Order Found`, `In Transit`, `1Z999AA10123456784`, `2026-12-10`, normalized JSON |
| 9 | `08-admin-audit-history-and-in-progress.png` | Immutable Approval Audits / Event Timeline & `In Progress` ticket status |
