# AgentFlow AI — UiPath Workflows Backup & Contract Reference

This directory is the repository backup location for the UiPath Studio Web / Automation Cloud workflows integrated with **AgentFlow AI**.

> [!IMPORTANT]
> **Documentation vs. Export Status:** No workflow source files (`.xaml`, `project.json`, or `.nupkg`) have been exported from UiPath Studio Web into this folder yet. This file documents the verified Orchestrator deployments, execution flow, and input/output contracts observed from the AgentFlow backend integration.

---

## Backup Status Matrix

| Workflow / Process | Orchestrator Version | Contract & Deployment Docs | Studio Web Source Export (`Main.xaml`, `project.json`) | Published `.nupkg` Backup |
| --- | --- | --- | --- | --- |
| `AgentFlow_TicketProcessor` | `1.0.0` | **Documented** | Not yet exported | Not yet exported |
| `AgentFlow_OrderStatusLookup.process.RPA.Workflow` | `1.0.2` | **Documented** | Not yet exported | Not yet exported |
| `AgentFlow_OrderStatusLookup` *(superseded)* | `1.0.1` | **Documented (Legacy Note)** | Not yet exported | Not yet exported |

---

## Orchestrator Deployment & Release Details

- **Target Orchestrator Folder:** `Shared`
- **Execution Runtime:** Cloud Robot - Serverless (`RuntimeType = "Serverless"`, configurable via `UIPATH_RUNTIME_TYPE`)
- **Dispatch Strategy (`StartJobs`):** `ModernJobsCount` (`JobsCount = 1`)
- **Cancellation Strategy (`StopJob`):** `Cancel`
- **Entry Point:** `Main.xaml`
- **Dynamic Release Discovery:** AgentFlow queries `GET /odata/Releases` in `Shared` dynamically rather than hardcoding `ReleaseKey` values, ranking exact `Name` matches, `ProcessKey` matches, semantic `ProcessVersion` descending, and release `Id` descending.

| Deployed Release Name | Version | ReleaseKey (`Key`) | Package / ProcessKey | Routing Rule in AgentFlow |
| --- | --- | --- | --- | --- |
| `AgentFlow_TicketProcessor` | `1.0.0` | `69b912bd-1cc1-4fe0-91a8-543bf1af894b` | `Solution.20.process.RPA.Workflow` | Default route for all ticket categories/actions except `ORDER_STATUS` + `order_status_lookup` |
| `AgentFlow_OrderStatusLookup.process.RPA.Workflow` | `1.0.2` | `3d800c3f-85e6-4203-9b13-302463392219` | `AgentFlow_OrderStatusLookup.process.RPA.Workflow` | Explicit route for `ORDER_STATUS` tickets dispatched with action `order_status_lookup` |
| `AgentFlow_OrderStatusLookup` | `1.0.1` | `c199126f-bef7-4986-92a7-9cb4cdd618da` | `AgentFlow_OrderStatusLookup.process.RPA.Workflow` | Superseded by `v1.0.2`; blocked as a routing mismatch if selected manually when `v1.0.2` is present |

### Governance & Safeguards Enforced by AgentFlow
- Tickets must reach `APPROVED` status via explicit human approval before any job is dispatched to Orchestrator.
- Duplicate submissions while a job is `QUEUED`, `RUNNING`, or `SUCCEEDED` are blocked (`HTTP 409`); retries after `FAILED` or `CANCELLED` require explicit `allow_retry=true`.
- Successful UiPath job completion (`execution_status = SUCCEEDED`) **never** automatically marks a support ticket as `RESOLVED`.
- AgentFlow normalizes doubly-encoded JSON output strings (such as `"\"COMPLETED\""`) into structured JSON on ingestion and read.

---

## 1. `AgentFlow_TicketProcessor` (`v1.0.0`)

- **Backup State:** Documented only (not yet exported from UiPath Studio Web).
- **Release Name:** `AgentFlow_TicketProcessor`
- **Purpose:** General-purpose support ticket processing workflow for non-order-lookup automation actions (`dispatch_automation`, refund/general validation checks, etc.).
- **Execution Flow:**
  1. AgentFlow verifies human approval and dispatches a `Serverless` `StartJobs` request with `in_*` ticket metadata.
  2. `Main.xaml` receives the approved ticket reference, category, action, optional order reference, and approving admin email.
  3. The workflow executes validation/processing steps and finishes with structured completion status and summary outputs.
  4. AgentFlow polls or syncs `GET /odata/Jobs({Id})`, maps Orchestrator state (`Pending` -> `QUEUED`, `Running` -> `RUNNING`, `Successful` -> `SUCCEEDED`, `Faulted`/`Suspended` -> `FAILED`, `Stopped` -> `CANCELLED`), and stores normalized `output_arguments` in `execution_jobs`.

### Input Arguments (`StartJobs` -> `InputArguments`)

| Argument | Direction | Type | Description |
| --- | --- | --- | --- |
| `in_ticketId` | `In` | `String` | Internal AgentFlow ticket UUID |
| `in_ticketNumber` | `In` | `String` | Sequential ticket reference (e.g., `AF-YYYY-NNNNN`) |
| `in_category` | `In` | `String` | AI/admin ticket category (`GENERAL_ENQUIRY`, `REFUND_REQUEST`, `TECHNICAL_ISSUE`, `PRODUCT_QUESTION`, etc.) |
| `in_action` | `In` | `String` | Requested automation action (`dispatch_automation`, etc.) |
| `in_orderReference` | `In` | `String` | Order reference string if supplied, otherwise empty string `""` |
| `in_approvedByEmail` | `In` | `String` | Email of the administrator who approved execution |

### Output Arguments (`Jobs(Id)` -> `OutputArguments`)

| Argument | Direction | Type | Description |
| --- | --- | --- | --- |
| `out_referenceId` | `Out` | `String` | Echoed ticket or reference identifier |
| `out_status` | `Out` | `String` | Completion status indicator (e.g., `COMPLETED`) |
| `out_summary` | `Out` | `String` | Human-readable summary of workflow validation/execution |

---

## 2. `AgentFlow_OrderStatusLookup` (`v1.0.2`)

- **Backup State:** Documented only (not yet exported from UiPath Studio Web).
- **Release Name:** `AgentFlow_OrderStatusLookup.process.RPA.Workflow`
- **Purpose:** Dedicated order status, carrier tracking, and estimated delivery lookup automation for approved `ORDER_STATUS` tickets.
- **Execution Flow:**
  1. Customer submits an `ORDER_STATUS` request (AgentFlow extracts and uppercases `ORD-<digits>` from the customer message if the optional order-reference field was blank).
  2. Ticket enters `PENDING_APPROVAL`; an admin reviews and approves it (`APPROVED`).
  3. Dispatch is blocked by AgentFlow (`ORDER_REFERENCE_REQUIRED`) if `order_reference` is missing.
  4. When dispatched with action `order_status_lookup`, AgentFlow dynamically selects the `v1.0.2` release (`3d800c3f-85e6-4203-9b13-302463392219`) and sends `StartJobs` with `RuntimeType = "Serverless"`.
  5. `Main.xaml` receives `in_orderReference` and queries the order data source (designed around the mock order catalog in `../backend/app/data/mock_orders.json` / `GET /api/admin/orders/{order_reference}`).
  6. The workflow returns shipment status, tracking number, estimated delivery date, and summary — or an explicit `NOT FOUND` / `MISSING_ORDER_REFERENCE` status.
  7. AgentFlow normalizes `OutputArguments`, derives `OrderLookupResultOut` (`FOUND`, `NOT_FOUND`, `MISSING_REFERENCE`, or `MALFORMED`), and displays the structured result card in the Admin Dashboard without auto-resolving the ticket.

### Input Arguments (`StartJobs` -> `InputArguments`)

| Argument | Direction | Type | Description |
| --- | --- | --- | --- |
| `in_ticketId` | `In` | `String` | Internal AgentFlow ticket UUID |
| `in_ticketNumber` | `In` | `String` | Sequential ticket reference (e.g., `AF-YYYY-NNNNN`) |
| `in_category` | `In` | `String` | `ORDER_STATUS` |
| `in_action` | `In` | `String` | `order_status_lookup` |
| `in_orderReference` | `In` | `String` | Normalized uppercase order reference (e.g., `ORD-88109`) |
| `in_approvedByEmail` | `In` | `String` | Email of the administrator who approved execution |

### Output Arguments (`Jobs(Id)` -> `OutputArguments`)

| Argument | Direction | Type | Description |
| --- | --- | --- | --- |
| `out_referenceId` | `Out` | `String` | Matching order or ticket reference ID |
| `out_orderStatus` | `Out` | `String` | Fulfillment state (`In Transit`, `Delivered`, `Shipped`, `Out for Delivery`, `Processing`, `Delayed`), or `NOT FOUND` / `MISSING_ORDER_REFERENCE` |
| `out_trackingNumber` | `Out` | `String` | Carrier tracking number (or empty string `""` when not found/unassigned) |
| `out_estimatedDelivery` | `Out` | `String` | Estimated delivery date `YYYY-MM-DD` (or empty string `""` when unavailable) |
| `out_summary` | `Out` | `String` | Human-readable summary of lookup outcome |

### Recorded Live `v1.0.2` Execution Reference (Historical Audit Record)

- **Job ID / Key:** `767362083` (`73d6ac32-fe7e-4200-a7b4-94c9a2e8a452`)
- **Release & Action:** `AgentFlow_OrderStatusLookup.process.RPA.Workflow` (`v1.0.2`, ReleaseKey `3d800c3f-85e6-4203-9b13-302463392219`), `action = order_status_lookup` for ticket `AF-2026-10008` (`ORD-88109`)
- **Execution State & Timestamps (UTC):** Queued `2026-12-07T11:46:23Z` -> Started `2026-12-07T11:46:24Z` -> Completed `2026-12-07T11:46:27Z` (`SUCCEEDED`, synced at `2026-12-07T11:46:29Z`)
- **Normalized Result & Ticket Safeguard:** Returned `out_referenceId = "ORD-88109"`, `out_orderStatus = "In Transit"`, `out_trackingNumber = "1Z999AA10123456784"`, `out_estimatedDelivery = "2026-12-10"`; ticket `AF-2026-10008` remained `IN_PROGRESS` without automatic resolution.

---

## Backup Files Still Needed from UiPath Studio Web / Orchestrator

To complete a full offline source backup of both cloud automations inside this directory, export the following projects from **UiPath Studio Web** (and optionally download the published packages from **Orchestrator -> Tenant / Folder -> Packages**):

1. **`uipath-workflows/AgentFlow_TicketProcessor/`** (`v1.0.0`):
   - Studio Web project export (extracted `.zip` or project folder) containing:
     - `Main.xaml`
     - `project.json`
     - Any invoked sub-workflows, expressions, or Studio Web project metadata files
   - Optional exact runtime artifact: `*.nupkg` (`v1.0.0`)
2. **`uipath-workflows/AgentFlow_OrderStatusLookup/`** (`v1.0.2`):
   - Studio Web project export (extracted `.zip` or project folder) containing:
     - `Main.xaml`
     - `project.json`
     - Any invoked sub-workflows, HTTP/data-lookup activities, argument definitions, or Studio Web metadata files
   - Optional exact runtime artifact: `*.nupkg` (`v1.0.2`)

> [!CAUTION]
> Never store UiPath OAuth client secrets, API tokens, tenant credentials, or real `.env` files inside `uipath-workflows/`.
