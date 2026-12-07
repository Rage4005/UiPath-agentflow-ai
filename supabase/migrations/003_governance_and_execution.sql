-- ============================================================================
-- AgentFlow AI - Enterprise Governance, Audit Trail & Execution Tracking
-- Migration: 003_governance_and_execution.sql
-- ============================================================================

DO $$ BEGIN
    CREATE TYPE public.execution_status AS ENUM (
        'NOT_REQUESTED',
        'AWAITING_APPROVAL',
        'APPROVED',
        'QUEUED',
        'RUNNING',
        'SUCCEEDED',
        'FAILED',
        'CANCELLED'
    );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

ALTER TABLE public.tickets
    ADD COLUMN IF NOT EXISTS execution_status public.execution_status NOT NULL DEFAULT 'NOT_REQUESTED',
    ADD COLUMN IF NOT EXISTS execution_provider TEXT NOT NULL DEFAULT 'none',
    ADD COLUMN IF NOT EXISTS execution_result TEXT DEFAULT NULL,
    ADD COLUMN IF NOT EXISTS messaging_status TEXT NOT NULL DEFAULT 'NOT_APPLICABLE',
    ADD COLUMN IF NOT EXISTS escalated BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS resolution_confirmed BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS resolution_note TEXT DEFAULT NULL;

-- Immutable Approval Audit Logs (append-only)
CREATE TABLE IF NOT EXISTS public.approval_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID NOT NULL REFERENCES public.tickets(id) ON DELETE CASCADE,
    admin_user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE RESTRICT,
    admin_email TEXT NOT NULL,
    admin_name TEXT NOT NULL,
    original_ai_response TEXT NOT NULL,
    edited_response TEXT DEFAULT NULL,
    final_response TEXT DEFAULT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('APPROVED', 'EDITED_AND_APPROVED', 'REJECTED')),
    decision_reason TEXT DEFAULT NULL,
    execution_status public.execution_status NOT NULL,
    execution_result TEXT DEFAULT NULL,
    messaging_status TEXT NOT NULL DEFAULT 'NOT_APPLICABLE',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_approval_audit_ticket_id ON public.approval_audit_logs(ticket_id, created_at DESC);

ALTER TABLE public.approval_audit_logs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Staff can view approval audit logs" ON public.approval_audit_logs;
CREATE POLICY "Staff can view approval audit logs"
    ON public.approval_audit_logs FOR SELECT
    USING (public.is_staff());

DROP POLICY IF EXISTS "Staff can insert approval audit logs" ON public.approval_audit_logs;
CREATE POLICY "Staff can insert approval audit logs"
    ON public.approval_audit_logs FOR INSERT
    WITH CHECK (public.is_staff());
