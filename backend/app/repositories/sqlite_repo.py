import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from app.core.output_normalization import normalize_optional_output_arguments
from app.core.security import hash_password
from app.models.schemas import (
    ActivityItem,
    ApprovalAuditOut,
    ApprovalDecisionType,
    ApprovalStatus,
    ExecutionJobOut,
    ExecutionStatus,
    MessagingDeliveryStatus,
    TicketCategory,
    TicketDetail,
    TicketHistoryOut,
    TicketMessageOut,
    TicketPriority,
    TicketStatus,
    TicketSummary,
    UserProfile,
    UserRole,
)
from app.repositories.base import Repository


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


class SqliteRepository(Repository):
    """Local SQLite repository mirroring the Supabase PostgreSQL schema for offline dev & testing."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def initialize(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS profiles (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    full_name TEXT NOT NULL,
                    company TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL DEFAULT 'customer',
                    password_hash TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ticket_seq (
                    id INTEGER PRIMARY KEY AUTOINCREMENT
                );

                CREATE TABLE IF NOT EXISTS tickets (
                    id TEXT PRIMARY KEY,
                    ticket_number TEXT NOT NULL UNIQUE,
                    customer_id TEXT NOT NULL REFERENCES profiles(id),
                    customer_name TEXT NOT NULL,
                    customer_email TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    description TEXT NOT NULL,
                    order_reference TEXT,
                    category TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    status TEXT NOT NULL,
                    approval_status TEXT NOT NULL,
                    requires_human_approval INTEGER NOT NULL DEFAULT 0,
                    approval_reason TEXT,
                    execution_status TEXT NOT NULL DEFAULT 'NOT_REQUESTED',
                    execution_provider TEXT NOT NULL DEFAULT 'none',
                    execution_result TEXT,
                    external_job_id TEXT,
                    messaging_status TEXT NOT NULL DEFAULT 'NOT_APPLICABLE',
                    escalated INTEGER NOT NULL DEFAULT 0,
                    resolution_confirmed INTEGER NOT NULL DEFAULT 0,
                    resolution_note TEXT,
                    ai_provider TEXT NOT NULL DEFAULT 'heuristic',
                    ai_confidence REAL NOT NULL DEFAULT 0.0,
                    ai_reasoning TEXT NOT NULL DEFAULT '',
                    suggested_response TEXT NOT NULL DEFAULT '',
                    approved_response TEXT,
                    assigned_to TEXT REFERENCES profiles(id),
                    dedup_fingerprint TEXT NOT NULL,
                    metadata TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    resolved_at TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_sqlite_tickets_customer ON tickets(customer_id);
                CREATE INDEX IF NOT EXISTS idx_sqlite_tickets_status ON tickets(status);
                CREATE INDEX IF NOT EXISTS idx_sqlite_tickets_priority ON tickets(priority);
                CREATE INDEX IF NOT EXISTS idx_sqlite_tickets_dedup ON tickets(customer_id, dedup_fingerprint, created_at);

                CREATE TABLE IF NOT EXISTS ticket_messages (
                    id TEXT PRIMARY KEY,
                    ticket_id TEXT NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
                    sender_id TEXT REFERENCES profiles(id),
                    sender_role TEXT NOT NULL,
                    sender_name TEXT NOT NULL,
                    content TEXT NOT NULL,
                    is_internal_note INTEGER NOT NULL DEFAULT 0,
                    is_ai_draft INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ticket_history (
                    id TEXT PRIMARY KEY,
                    ticket_id TEXT NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
                    actor_id TEXT REFERENCES profiles(id),
                    actor_name TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    previous_value TEXT,
                    new_value TEXT,
                    details TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS approval_audit_logs (
                    id TEXT PRIMARY KEY,
                    ticket_id TEXT NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
                    admin_user_id TEXT NOT NULL REFERENCES profiles(id),
                    admin_email TEXT NOT NULL,
                    admin_name TEXT NOT NULL,
                    original_ai_response TEXT NOT NULL,
                    edited_response TEXT,
                    final_response TEXT,
                    decision TEXT NOT NULL,
                    decision_reason TEXT,
                    execution_status TEXT NOT NULL,
                    execution_result TEXT,
                    messaging_status TEXT NOT NULL DEFAULT 'NOT_APPLICABLE',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS execution_jobs (
                    id TEXT PRIMARY KEY,
                    ticket_id TEXT NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
                    attempt_number INTEGER NOT NULL DEFAULT 1,
                    provider TEXT NOT NULL DEFAULT 'uipath',
                    external_job_id TEXT,
                    external_job_key TEXT,
                    release_key TEXT,
                    process_name TEXT,
                    action TEXT NOT NULL,
                    admin_user_id TEXT NOT NULL REFERENCES profiles(id),
                    admin_email TEXT NOT NULL,
                    admin_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    started_at TEXT,
                    completed_at TEXT,
                    output_arguments TEXT,
                    error_details TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_sqlite_execution_jobs_ticket ON execution_jobs(ticket_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_sqlite_execution_jobs_ext_id ON execution_jobs(external_job_id);
                """
            )

            self._ensure_sqlite_migrations(conn)

            existing = conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0]
            if existing == 0:
                self._seed_demo_data(conn)

    def _ensure_sqlite_migrations(self, conn: sqlite3.Connection) -> None:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(tickets)").fetchall()}
        migrations = [
            ("execution_status", "TEXT NOT NULL DEFAULT 'NOT_REQUESTED'"),
            ("execution_provider", "TEXT NOT NULL DEFAULT 'none'"),
            ("execution_result", "TEXT"),
            ("external_job_id", "TEXT"),
            ("messaging_status", "TEXT NOT NULL DEFAULT 'NOT_APPLICABLE'"),
            ("escalated", "INTEGER NOT NULL DEFAULT 0"),
            ("resolution_confirmed", "INTEGER NOT NULL DEFAULT 0"),
            ("resolution_note", "TEXT"),
        ]
        for col_name, col_def in migrations:
            if col_name not in cols:
                conn.execute(f"ALTER TABLE tickets ADD COLUMN {col_name} {col_def}")

        # Ensure any pre-existing seeded refund draft uses the safer non-claiming text
        safe_refund = (
            "Thank you for contacting AgentFlow Support regarding order ORD-88412. "
            "We understand that you have reported a duplicate charge of $1,250. "
            "Your request has been submitted for review by our support team. "
            "We will update you once the billing information has been verified."
        )
        conn.execute(
            """
            UPDATE tickets
            SET suggested_response = ?,
                execution_status = CASE WHEN requires_human_approval = 1 AND execution_status = 'NOT_REQUESTED' THEN 'AWAITING_APPROVAL' ELSE execution_status END,
                escalated = CASE WHEN priority = 'HIGH' THEN 1 ELSE escalated END
            WHERE dedup_fingerprint = 'seed-double-charge-ord-88412'
              AND suggested_response LIKE '%verified the duplicate billing alert%'
            """,
            (safe_refund,),
        )

    def _next_ticket_number(self, conn: sqlite3.Connection) -> str:
        cur = conn.execute("INSERT INTO ticket_seq DEFAULT VALUES")
        seq_val = cur.lastrowid + 10000
        year = datetime.now(timezone.utc).year
        return f"AF-{year}-{seq_val:05d}"

    def _seed_demo_data(self, conn: sqlite3.Connection) -> None:
        now = datetime.now(timezone.utc)
        admin_id = str(uuid.uuid4())
        customer_id = str(uuid.uuid4())
        customer2_id = str(uuid.uuid4())

        users = [
            (
                admin_id,
                "admin@agentflow.local",
                "Elena Vance",
                "AgentFlow Operations",
                UserRole.ADMIN.value,
                hash_password("AdminPass123!"),
                (now - timedelta(days=10)).isoformat(),
                (now - timedelta(days=10)).isoformat(),
            ),
            (
                customer_id,
                "customer@acme.example",
                "Marcus Sterling",
                "Acme Logistics",
                UserRole.CUSTOMER.value,
                hash_password("CustomerPass123!"),
                (now - timedelta(days=7)).isoformat(),
                (now - timedelta(days=7)).isoformat(),
            ),
            (
                customer2_id,
                "sara.chen@northstar.example",
                "Sara Chen",
                "Northstar Retail",
                UserRole.CUSTOMER.value,
                hash_password("CustomerPass123!"),
                (now - timedelta(days=5)).isoformat(),
                (now - timedelta(days=5)).isoformat(),
            ),
        ]
        conn.executemany(
            """
            INSERT INTO profiles (id, email, full_name, company, role, password_hash, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            users,
        )

        sample_tickets = [
            {
                "id": str(uuid.uuid4()),
                "customer_id": customer_id,
                "customer_name": "Marcus Sterling",
                "customer_email": "customer@acme.example",
                "subject": "Double charge on annual enterprise invoice",
                "description": "We were billed twice for order ORD-88412 ($1,250) and need an immediate refund for the duplicate transaction.",
                "order_reference": "ORD-88412",
                "category": TicketCategory.REFUND_REQUEST.value,
                "priority": TicketPriority.HIGH.value,
                "status": TicketStatus.PENDING_APPROVAL.value,
                "approval_status": ApprovalStatus.PENDING.value,
                "requires_human_approval": 1,
                "approval_reason": "Refund request requires human authorization; Billing dispute requires human authorization; Financial amount requires billing verification",
                "execution_status": ExecutionStatus.AWAITING_APPROVAL.value,
                "escalated": 1,
                "resolution_confirmed": 0,
                "ai_confidence": 0.942,
                "ai_reasoning": "Classified as REFUND_REQUEST with HIGH priority due to double-charge indicator and $1,250 amount. Escalated due to HIGH priority.",
                "suggested_response": "Thank you for contacting AgentFlow Support regarding order ORD-88412. We understand that you have reported a duplicate charge of $1,250. Your request has been submitted for review by our support team. We will update you once the billing information has been verified.",
                "approved_response": None,
                "dedup_fingerprint": "seed-double-charge-ord-88412",
                "hours_ago": 3,
                "resolved_at": None,
            },
            {
                "id": str(uuid.uuid4()),
                "customer_id": customer2_id,
                "customer_name": "Sara Chen",
                "customer_email": "sara.chen@northstar.example",
                "subject": "SSO SAML callback returning 500 timeout",
                "description": "Our workspace login via Okta SSO fails intermittently with HTTP 500 timeout since 09:00 UTC.",
                "order_reference": None,
                "category": TicketCategory.TECHNICAL_ISSUE.value,
                "priority": TicketPriority.HIGH.value,
                "status": TicketStatus.IN_PROGRESS.value,
                "approval_status": ApprovalStatus.NOT_REQUIRED.value,
                "requires_human_approval": 0,
                "approval_reason": None,
                "execution_status": ExecutionStatus.NOT_REQUESTED.value,
                "escalated": 1,
                "resolution_confirmed": 0,
                "ai_confidence": 0.915,
                "ai_reasoning": "Classified as TECHNICAL_ISSUE with HIGH priority due to SSO and 500 timeout failure. Escalated due to HIGH priority.",
                "suggested_response": "Thank you for reporting this technical issue. Because this has been marked HIGH priority, it is queued for escalated review. Your report has been logged for review by our support team.",
                "approved_response": None,
                "dedup_fingerprint": "seed-sso-saml-500",
                "hours_ago": 6,
                "resolved_at": None,
            },
            {
                "id": str(uuid.uuid4()),
                "customer_id": customer_id,
                "customer_name": "Marcus Sterling",
                "customer_email": "customer@acme.example",
                "subject": "Shipment tracking ETA for hardware kit",
                "description": "Can you confirm the delivery status and carrier tracking number for order ORD-88109?",
                "order_reference": "ORD-88109",
                "category": TicketCategory.ORDER_STATUS.value,
                "priority": TicketPriority.MEDIUM.value,
                "status": TicketStatus.OPEN.value,
                "approval_status": ApprovalStatus.NOT_REQUIRED.value,
                "requires_human_approval": 0,
                "approval_reason": None,
                "execution_status": ExecutionStatus.NOT_REQUESTED.value,
                "escalated": 0,
                "resolution_confirmed": 0,
                "ai_confidence": 0.891,
                "ai_reasoning": "Classified as ORDER_STATUS with MEDIUM priority.",
                "suggested_response": "Thank you for contacting AgentFlow Support regarding order ORD-88109. We have logged your order status enquiry for review. No shipment or carrier confirmation has been retrieved automatically yet; our support team will check the order records and provide an update.",
                "approved_response": None,
                "dedup_fingerprint": "seed-order-ord-88109",
                "hours_ago": 14,
                "resolved_at": None,
            },
            {
                "id": str(uuid.uuid4()),
                "customer_id": customer2_id,
                "customer_name": "Sara Chen",
                "customer_email": "sara.chen@northstar.example",
                "subject": "Does Enterprise plan support custom retention policies?",
                "description": "We want to know if audit logs can be exported automatically and retained for 7 years.",
                "order_reference": None,
                "category": TicketCategory.PRODUCT_QUESTION.value,
                "priority": TicketPriority.LOW.value,
                "status": TicketStatus.RESOLVED.value,
                "approval_status": ApprovalStatus.NOT_REQUIRED.value,
                "requires_human_approval": 0,
                "approval_reason": None,
                "execution_status": ExecutionStatus.NOT_REQUESTED.value,
                "escalated": 0,
                "resolution_confirmed": 1,
                "ai_confidence": 0.864,
                "ai_reasoning": "Classified as PRODUCT_QUESTION with LOW priority.",
                "suggested_response": "Yes, Enterprise workspaces support configurable 7-year audit log retention and scheduled SIEM exports.",
                "approved_response": "Yes, Enterprise workspaces support configurable 7-year audit log retention and scheduled SIEM exports.",
                "dedup_fingerprint": "seed-retention-policies",
                "hours_ago": 36,
                "resolved_at": (now - timedelta(hours=30)).isoformat(),
            },
        ]

        for item in sample_tickets:
            ticket_num = self._next_ticket_number(conn)
            created_iso = (now - timedelta(hours=item["hours_ago"])).isoformat()
            conn.execute(
                """
                INSERT INTO tickets (
                    id, ticket_number, customer_id, customer_name, customer_email,
                    subject, description, order_reference, category, priority, status,
                    approval_status, requires_human_approval, approval_reason,
                    execution_status, execution_provider, execution_result, messaging_status,
                    escalated, resolution_confirmed, resolution_note,
                    ai_provider, ai_confidence, ai_reasoning, suggested_response,
                    approved_response, assigned_to, dedup_fingerprint, metadata,
                    created_at, updated_at, resolved_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["id"],
                    ticket_num,
                    item["customer_id"],
                    item["customer_name"],
                    item["customer_email"],
                    item["subject"],
                    item["description"],
                    item["order_reference"],
                    item["category"],
                    item["priority"],
                    item["status"],
                    item["approval_status"],
                    item["requires_human_approval"],
                    item["approval_reason"],
                    item["execution_status"],
                    "none",
                    None,
                    MessagingDeliveryStatus.NOT_APPLICABLE.value,
                    item["escalated"],
                    item["resolution_confirmed"],
                    "Customer confirmed retention policy documentation answered question." if item["resolution_confirmed"] else None,
                    "heuristic",
                    item["ai_confidence"],
                    item["ai_reasoning"],
                    item["suggested_response"],
                    item["approved_response"],
                    admin_id if item["status"] in (TicketStatus.IN_PROGRESS.value, TicketStatus.RESOLVED.value) else None,
                    item["dedup_fingerprint"],
                    json.dumps({"source": "seed"}),
                    created_iso,
                    created_iso,
                    item["resolved_at"],
                ),
            )
            # Initial customer message
            conn.execute(
                """
                INSERT INTO ticket_messages (id, ticket_id, sender_id, sender_role, sender_name, content, is_internal_note, is_ai_draft, created_at)
                VALUES (?, ?, ?, 'customer', ?, ?, 0, 0, ?)
                """,
                (str(uuid.uuid4()), item["id"], item["customer_id"], item["customer_name"], item["description"], created_iso),
            )
            # AI triage message or draft
            conn.execute(
                """
                INSERT INTO ticket_messages (id, ticket_id, sender_id, sender_role, sender_name, content, is_internal_note, is_ai_draft, created_at)
                VALUES (?, ?, NULL, 'ai', 'AgentFlow AI Engine', ?, 0, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    item["id"],
                    item["suggested_response"],
                    1 if item["requires_human_approval"] else 0,
                    (now - timedelta(hours=item["hours_ago"], minutes=-1)).isoformat(),
                ),
            )
            # History entries
            conn.execute(
                """
                INSERT INTO ticket_history (id, ticket_id, actor_id, actor_name, actor_role, event_type, previous_value, new_value, details, created_at)
                VALUES (?, ?, ?, ?, 'customer', 'CREATED', NULL, ?, '{}', ?)
                """,
                (str(uuid.uuid4()), item["id"], item["customer_id"], item["customer_name"], ticket_num, created_iso),
            )
            conn.execute(
                """
                INSERT INTO ticket_history (id, ticket_id, actor_id, actor_name, actor_role, event_type, previous_value, new_value, details, created_at)
                VALUES (?, ?, NULL, 'AgentFlow AI Engine', 'ai', 'AI_CLASSIFIED', NULL, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    item["id"],
                    f"{item['category']} / {item['priority']}",
                    json.dumps({"requires_human_approval": bool(item["requires_human_approval"])}),
                    (now - timedelta(hours=item["hours_ago"], minutes=-1)).isoformat(),
                ),
            )

    def health_check(self) -> bool:
        try:
            with self._conn() as conn:
                conn.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    def _row_to_user(self, row: sqlite3.Row) -> UserProfile:
        return UserProfile(
            id=row["id"],
            email=row["email"],
            full_name=row["full_name"],
            company=row["company"] or "",
            role=UserRole(row["role"]),
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    def _row_to_ticket_summary(self, row: sqlite3.Row) -> TicketSummary:
        return TicketSummary(
            id=row["id"],
            ticket_number=row["ticket_number"],
            customer_id=row["customer_id"],
            customer_name=row["customer_name"],
            customer_email=row["customer_email"],
            subject=row["subject"],
            description=row["description"],
            order_reference=row["order_reference"],
            category=TicketCategory(row["category"]),
            priority=TicketPriority(row["priority"]),
            status=TicketStatus(row["status"]),
            approval_status=ApprovalStatus(row["approval_status"]),
            requires_human_approval=bool(row["requires_human_approval"]),
            approval_reason=row["approval_reason"],
            execution_status=ExecutionStatus(row["execution_status"]),
            execution_provider=row["execution_provider"] or "none",
            execution_result=row["execution_result"],
            external_job_id=row["external_job_id"] if "external_job_id" in row.keys() else None,
            messaging_status=MessagingDeliveryStatus(row["messaging_status"] or "NOT_APPLICABLE"),
            escalated=bool(row["escalated"]),
            resolution_confirmed=bool(row["resolution_confirmed"]),
            resolution_note=row["resolution_note"],
            ai_provider=row["ai_provider"],
            ai_confidence=float(row["ai_confidence"]),
            ai_reasoning=row["ai_reasoning"],
            suggested_response=row["suggested_response"],
            approved_response=row["approved_response"],
            assigned_to=row["assigned_to"],
            metadata=json.loads(row["metadata"] or "{}"),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            resolved_at=_parse_dt(row["resolved_at"]),
        )

    def get_user_by_id(self, user_id: str) -> UserProfile | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM profiles WHERE id = ?", (user_id,)).fetchone()
            return self._row_to_user(row) if row else None

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM profiles WHERE LOWER(email) = LOWER(?)", (email,)).fetchone()
            if not row:
                return None
            return dict(row)

    def create_user(
        self,
        email: str,
        full_name: str,
        company: str,
        role: UserRole,
        password_hash: str | None = None,
        user_id: str | None = None,
    ) -> UserProfile:
        uid = user_id or str(uuid.uuid4())
        now_iso = _utc_now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO profiles (id, email, full_name, company, role, password_hash, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (uid, email.lower(), full_name, company, role.value, password_hash, now_iso, now_iso),
            )
            row = conn.execute("SELECT * FROM profiles WHERE id = ?", (uid,)).fetchone()
            return self._row_to_user(row)

    def find_recent_duplicate_ticket(
        self,
        customer_id: str,
        dedup_fingerprint: str,
        within_hours: int = 24,
    ) -> TicketSummary | None:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=within_hours)).isoformat()
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT * FROM tickets
                WHERE customer_id = ?
                  AND dedup_fingerprint = ?
                  AND status NOT IN ('RESOLVED', 'CLOSED')
                  AND created_at >= ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (customer_id, dedup_fingerprint, cutoff),
            ).fetchone()
            return self._row_to_ticket_summary(row) if row else None

    def create_ticket(self, data: dict[str, Any]) -> TicketSummary:
        ticket_id = str(uuid.uuid4())
        now_iso = _utc_now_iso()
        with self._conn() as conn:
            ticket_number = self._next_ticket_number(conn)
            conn.execute(
                """
                INSERT INTO tickets (
                    id, ticket_number, customer_id, customer_name, customer_email,
                    subject, description, order_reference, category, priority, status,
                    approval_status, requires_human_approval, approval_reason,
                    execution_status, execution_provider, execution_result, external_job_id, messaging_status,
                    escalated, resolution_confirmed, resolution_note,
                    ai_provider, ai_confidence, ai_reasoning, suggested_response,
                    approved_response, assigned_to, dedup_fingerprint, metadata,
                    created_at, updated_at, resolved_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_id,
                    ticket_number,
                    data["customer_id"],
                    data["customer_name"],
                    data["customer_email"],
                    data["subject"],
                    data["description"],
                    data.get("order_reference"),
                    data["category"],
                    data["priority"],
                    data["status"],
                    data["approval_status"],
                    1 if data["requires_human_approval"] else 0,
                    data.get("approval_reason"),
                    data.get("execution_status", ExecutionStatus.NOT_REQUESTED.value),
                    data.get("execution_provider", "none"),
                    data.get("execution_result"),
                    data.get("external_job_id"),
                    data.get("messaging_status", MessagingDeliveryStatus.NOT_APPLICABLE.value),
                    1 if data.get("escalated") else 0,
                    1 if data.get("resolution_confirmed") else 0,
                    data.get("resolution_note"),
                    data["ai_provider"],
                    data["ai_confidence"],
                    data["ai_reasoning"],
                    data["suggested_response"],
                    data.get("approved_response"),
                    data.get("assigned_to"),
                    data["dedup_fingerprint"],
                    json.dumps(data.get("metadata", {})),
                    now_iso,
                    now_iso,
                    None,
                ),
            )
            row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
            return self._row_to_ticket_summary(row)

    def get_ticket(self, ticket_id: str, include_internal: bool = False) -> TicketDetail | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM tickets WHERE id = ? OR ticket_number = ?", (ticket_id, ticket_id)).fetchone()
            if not row:
                return None
            summary = self._row_to_ticket_summary(row)

            msg_query = "SELECT * FROM ticket_messages WHERE ticket_id = ?"
            if not include_internal:
                msg_query += " AND is_internal_note = 0 AND is_ai_draft = 0"
            msg_query += " ORDER BY created_at ASC"
            msg_rows = conn.execute(msg_query, (summary.id,)).fetchall()
            messages = [
                TicketMessageOut(
                    id=m["id"],
                    ticket_id=m["ticket_id"],
                    sender_id=m["sender_id"],
                    sender_role=m["sender_role"],
                    sender_name=m["sender_name"],
                    content=m["content"],
                    is_internal_note=bool(m["is_internal_note"]),
                    is_ai_draft=bool(m["is_ai_draft"]),
                    created_at=datetime.fromisoformat(m["created_at"]),
                )
                for m in msg_rows
            ]

            hist_rows = conn.execute(
                "SELECT * FROM ticket_history WHERE ticket_id = ? ORDER BY created_at DESC",
                (summary.id,),
            ).fetchall()
            history = [
                TicketHistoryOut(
                    id=h["id"],
                    ticket_id=h["ticket_id"],
                    actor_id=h["actor_id"],
                    actor_name=h["actor_name"],
                    actor_role=h["actor_role"],
                    event_type=h["event_type"],
                    previous_value=h["previous_value"],
                    new_value=h["new_value"],
                    details=json.loads(h["details"] or "{}"),
                    created_at=datetime.fromisoformat(h["created_at"]),
                )
                for h in hist_rows
            ]

            approval_audits = self.list_approval_audits(summary.id) if include_internal else []
            execution_jobs = self.list_execution_jobs(summary.id) if include_internal else []

            return TicketDetail(
                **summary.model_dump(),
                messages=messages,
                history=history,
                approval_audits=approval_audits,
                execution_jobs=execution_jobs,
            )

    def list_tickets(
        self,
        customer_id: str | None = None,
        status: TicketStatus | None = None,
        priority: TicketPriority | None = None,
        category: TicketCategory | None = None,
        search: str | None = None,
        limit: int = 100,
    ) -> list[TicketSummary]:
        clauses: list[str] = []
        params: list[Any] = []

        if customer_id:
            clauses.append("customer_id = ?")
            params.append(customer_id)
        if status:
            clauses.append("status = ?")
            params.append(status.value)
        if priority:
            clauses.append("priority = ?")
            params.append(priority.value)
        if category:
            clauses.append("category = ?")
            params.append(category.value)
        if search:
            clauses.append("(LOWER(ticket_number) LIKE ? OR LOWER(subject) LIKE ? OR LOWER(customer_name) LIKE ? OR LOWER(customer_email) LIKE ?)")
            term = f"%{search.strip().lower()}%"
            params.extend([term, term, term, term])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM tickets {where_sql} ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._row_to_ticket_summary(r) for r in rows]

    def update_ticket(self, ticket_id: str, updates: dict[str, Any]) -> TicketSummary | None:
        if not updates:
            detail = self.get_ticket(ticket_id, include_internal=True)
            return TicketSummary(**detail.model_dump(exclude={"messages", "history"})) if detail else None

        fields = dict(updates)
        fields["updated_at"] = _utc_now_iso()
        set_clause = ", ".join(f"{k} = ?" for k in fields)
        values = list(fields.values()) + [ticket_id]

        with self._conn() as conn:
            conn.execute(f"UPDATE tickets SET {set_clause} WHERE id = ?", values)
            row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
            return self._row_to_ticket_summary(row) if row else None

    def add_message(
        self,
        ticket_id: str,
        sender_id: str | None,
        sender_role: str,
        sender_name: str,
        content: str,
        is_internal_note: bool = False,
        is_ai_draft: bool = False,
    ) -> TicketMessageOut:
        msg_id = str(uuid.uuid4())
        now_iso = _utc_now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO ticket_messages (id, ticket_id, sender_id, sender_role, sender_name, content, is_internal_note, is_ai_draft, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    msg_id,
                    ticket_id,
                    sender_id,
                    sender_role,
                    sender_name,
                    content,
                    1 if is_internal_note else 0,
                    1 if is_ai_draft else 0,
                    now_iso,
                ),
            )
            conn.execute("UPDATE tickets SET updated_at = ? WHERE id = ?", (now_iso, ticket_id))
        return TicketMessageOut(
            id=msg_id,
            ticket_id=ticket_id,
            sender_id=sender_id,
            sender_role=sender_role,
            sender_name=sender_name,
            content=content,
            is_internal_note=is_internal_note,
            is_ai_draft=is_ai_draft,
            created_at=datetime.fromisoformat(now_iso),
        )

    def add_history(
        self,
        ticket_id: str,
        actor_id: str | None,
        actor_name: str,
        actor_role: str,
        event_type: str,
        previous_value: str | None = None,
        new_value: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> TicketHistoryOut:
        hist_id = str(uuid.uuid4())
        now_iso = _utc_now_iso()
        payload = details or {}
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO ticket_history (id, ticket_id, actor_id, actor_name, actor_role, event_type, previous_value, new_value, details, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    hist_id,
                    ticket_id,
                    actor_id,
                    actor_name,
                    actor_role,
                    event_type,
                    previous_value,
                    new_value,
                    json.dumps(payload),
                    now_iso,
                ),
            )
        return TicketHistoryOut(
            id=hist_id,
            ticket_id=ticket_id,
            actor_id=actor_id,
            actor_name=actor_name,
            actor_role=actor_role,
            event_type=event_type,
            previous_value=previous_value,
            new_value=new_value,
            details=payload,
            created_at=datetime.fromisoformat(now_iso),
        )

    def add_approval_audit(
        self,
        ticket_id: str,
        admin_user_id: str,
        admin_email: str,
        admin_name: str,
        original_ai_response: str,
        edited_response: str | None,
        final_response: str | None,
        decision: ApprovalDecisionType,
        decision_reason: str | None,
        execution_status: ExecutionStatus,
        execution_result: str | None,
        messaging_status: MessagingDeliveryStatus,
    ) -> ApprovalAuditOut:
        audit_id = str(uuid.uuid4())
        now_iso = _utc_now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO approval_audit_logs (
                    id, ticket_id, admin_user_id, admin_email, admin_name,
                    original_ai_response, edited_response, final_response,
                    decision, decision_reason, execution_status, execution_result,
                    messaging_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    audit_id,
                    ticket_id,
                    admin_user_id,
                    admin_email,
                    admin_name,
                    original_ai_response,
                    edited_response,
                    final_response,
                    decision.value,
                    decision_reason,
                    execution_status.value,
                    execution_result,
                    messaging_status.value,
                    now_iso,
                ),
            )
        return ApprovalAuditOut(
            id=audit_id,
            ticket_id=ticket_id,
            admin_user_id=admin_user_id,
            admin_email=admin_email,
            admin_name=admin_name,
            original_ai_response=original_ai_response,
            edited_response=edited_response,
            final_response=final_response,
            decision=decision,
            decision_reason=decision_reason,
            execution_status=execution_status,
            execution_result=execution_result,
            messaging_status=messaging_status,
            created_at=datetime.fromisoformat(now_iso),
        )

    def list_approval_audits(self, ticket_id: str) -> list[ApprovalAuditOut]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM approval_audit_logs WHERE ticket_id = ? ORDER BY created_at DESC",
                (ticket_id,),
            ).fetchall()
        return [
            ApprovalAuditOut(
                id=r["id"],
                ticket_id=r["ticket_id"],
                admin_user_id=r["admin_user_id"],
                admin_email=r["admin_email"],
                admin_name=r["admin_name"],
                original_ai_response=r["original_ai_response"],
                edited_response=r["edited_response"],
                final_response=r["final_response"],
                decision=ApprovalDecisionType(r["decision"]),
                decision_reason=r["decision_reason"],
                execution_status=ExecutionStatus(r["execution_status"]),
                execution_result=r["execution_result"],
                messaging_status=MessagingDeliveryStatus(r["messaging_status"] or "NOT_APPLICABLE"),
                created_at=datetime.fromisoformat(r["created_at"]),
            )
            for r in rows
        ]

    def get_admin_metrics(self) -> dict[str, Any]:
        with self._conn() as conn:
            status_rows = conn.execute("SELECT status, COUNT(*) as cnt FROM tickets GROUP BY status").fetchall()
            priority_rows = conn.execute("SELECT priority, COUNT(*) as cnt FROM tickets GROUP BY priority").fetchall()
            category_rows = conn.execute("SELECT category, COUNT(*) as cnt FROM tickets GROUP BY category").fetchall()
            approval_queue_count = conn.execute(
                "SELECT COUNT(*) FROM tickets WHERE approval_status = 'PENDING'"
            ).fetchone()[0]

        status_map = {r["status"]: r["cnt"] for r in status_rows}
        priority_map = {r["priority"]: r["cnt"] for r in priority_rows}
        category_map = {r["category"]: r["cnt"] for r in category_rows}
        total = sum(status_map.values())

        return {
            "total_tickets": total,
            "open_tickets": status_map.get(TicketStatus.OPEN.value, 0),
            "pending_approval_tickets": status_map.get(TicketStatus.PENDING_APPROVAL.value, 0),
            "in_progress_tickets": status_map.get(TicketStatus.IN_PROGRESS.value, 0),
            "resolved_tickets": status_map.get(TicketStatus.RESOLVED.value, 0),
            "closed_tickets": status_map.get(TicketStatus.CLOSED.value, 0),
            "high_priority_tickets": priority_map.get(TicketPriority.HIGH.value, 0),
            "approval_queue_count": approval_queue_count,
            "priority_distribution": [
                {"priority": p, "count": priority_map.get(p.value, 0)} for p in TicketPriority
            ],
            "category_distribution": [
                {"category": c, "count": category_map.get(c.value, 0)} for c in TicketCategory
            ],
        }

    def get_recent_activity(self, limit: int = 20) -> list[ActivityItem]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT h.id, h.ticket_id, t.ticket_number, t.subject, h.actor_name,
                       h.actor_role, h.event_type, h.previous_value, h.new_value, h.created_at
                FROM ticket_history h
                JOIN tickets t ON t.id = h.ticket_id
                ORDER BY h.created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            ActivityItem(
                id=r["id"],
                ticket_id=r["ticket_id"],
                ticket_number=r["ticket_number"],
                subject=r["subject"],
                actor_name=r["actor_name"],
                actor_role=r["actor_role"],
                event_type=r["event_type"],
                previous_value=r["previous_value"],
                new_value=r["new_value"],
                created_at=datetime.fromisoformat(r["created_at"]),
            )
            for r in rows
        ]

    def claim_ticket_execution(
        self,
        ticket_id: str,
        allowed_statuses: list[ExecutionStatus],
        claim_status: ExecutionStatus = ExecutionStatus.QUEUED,
        claim_message: str = "Claiming execution slot...",
    ) -> TicketSummary | None:
        if not allowed_statuses:
            return None
        placeholders = ", ".join("?" for _ in allowed_statuses)
        now_iso = _utc_now_iso()
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                f"""
                UPDATE tickets
                SET execution_status = ?, execution_result = ?, updated_at = ?
                WHERE id = ?
                  AND approval_status = 'APPROVED'
                  AND execution_status IN ({placeholders})
                """,
                [claim_status.value, claim_message, now_iso, ticket_id] + [s.value for s in allowed_statuses],
            )
            if cur.rowcount != 1:
                return None
            row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
            return self._row_to_ticket_summary(row) if row else None

    def add_execution_job(
        self,
        ticket_id: str,
        attempt_number: int,
        provider: str,
        external_job_id: str | None,
        external_job_key: str | None,
        release_key: str | None,
        process_name: str | None,
        action: str,
        admin_user_id: str,
        admin_email: str,
        admin_name: str,
        status: ExecutionStatus,
        started_at: datetime | None = None,
        completed_at: datetime | None = None,
        output_arguments: dict[str, Any] | None = None,
        error_details: str | None = None,
    ) -> ExecutionJobOut:
        row_id = str(uuid.uuid4())
        now_iso = _utc_now_iso()
        started_iso = started_at.isoformat() if started_at else None
        completed_iso = completed_at.isoformat() if completed_at else None
        normalized_output = normalize_optional_output_arguments(output_arguments)
        out_json = json.dumps(normalized_output) if normalized_output is not None else None
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO execution_jobs (
                    id, ticket_id, attempt_number, provider, external_job_id, external_job_key,
                    release_key, process_name, action, admin_user_id, admin_email, admin_name,
                    status, started_at, completed_at, output_arguments, error_details, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row_id,
                    ticket_id,
                    attempt_number,
                    provider,
                    external_job_id,
                    external_job_key,
                    release_key,
                    process_name,
                    action,
                    admin_user_id,
                    admin_email,
                    admin_name,
                    status.value,
                    started_iso,
                    completed_iso,
                    out_json,
                    error_details,
                    now_iso,
                ),
            )
        return ExecutionJobOut(
            id=row_id,
            ticket_id=ticket_id,
            attempt_number=attempt_number,
            provider=provider,
            external_job_id=external_job_id,
            external_job_key=external_job_key,
            release_key=release_key,
            process_name=process_name,
            action=action,
            admin_user_id=admin_user_id,
            admin_email=admin_email,
            admin_name=admin_name,
            status=status,
            started_at=started_at,
            completed_at=completed_at,
            output_arguments=normalized_output,
            error_details=error_details,
            created_at=datetime.fromisoformat(now_iso),
        )

    def list_execution_jobs(self, ticket_id: str) -> list[ExecutionJobOut]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM execution_jobs WHERE ticket_id = ? ORDER BY created_at DESC, rowid DESC",
                (ticket_id,),
            ).fetchall()
        return [
            ExecutionJobOut(
                id=r["id"],
                ticket_id=r["ticket_id"],
                attempt_number=int(r["attempt_number"]),
                provider=r["provider"],
                external_job_id=r["external_job_id"],
                external_job_key=r["external_job_key"],
                release_key=r["release_key"],
                process_name=r["process_name"],
                action=r["action"],
                admin_user_id=r["admin_user_id"],
                admin_email=r["admin_email"],
                admin_name=r["admin_name"],
                status=ExecutionStatus(r["status"]),
                started_at=_parse_dt(r["started_at"]),
                completed_at=_parse_dt(r["completed_at"]),
                output_arguments=normalize_optional_output_arguments(r["output_arguments"]),
                error_details=r["error_details"],
                created_at=datetime.fromisoformat(r["created_at"]),
            )
            for r in rows
        ]
