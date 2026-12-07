-- ============================================================================
-- AgentFlow AI - Phase 3: Append-Only UiPath Execution Jobs Tracking
-- Migration: 005_execution_jobs.sql
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.execution_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID NOT NULL REFERENCES public.tickets(id) ON DELETE CASCADE,
    attempt_number INTEGER NOT NULL DEFAULT 1,
    provider TEXT NOT NULL DEFAULT 'uipath',
    external_job_id TEXT DEFAULT NULL,
    external_job_key TEXT DEFAULT NULL,
    release_key TEXT DEFAULT NULL,
    process_name TEXT DEFAULT NULL,
    action TEXT NOT NULL,
    admin_user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE RESTRICT,
    admin_email TEXT NOT NULL,
    admin_name TEXT NOT NULL,
    status public.execution_status NOT NULL,
    started_at TIMESTAMPTZ DEFAULT NULL,
    completed_at TIMESTAMPTZ DEFAULT NULL,
    output_arguments JSONB DEFAULT NULL,
    error_details TEXT DEFAULT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_execution_jobs_ticket_id
    ON public.execution_jobs(ticket_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_execution_jobs_external_job_id
    ON public.execution_jobs(external_job_id)
    WHERE external_job_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_execution_jobs_status
    ON public.execution_jobs(status);

ALTER TABLE public.execution_jobs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Staff can view execution jobs" ON public.execution_jobs;
CREATE POLICY "Staff can view execution jobs"
    ON public.execution_jobs FOR SELECT
    USING (public.is_staff());

DROP POLICY IF EXISTS "Staff can insert execution jobs" ON public.execution_jobs;
CREATE POLICY "Staff can insert execution jobs"
    ON public.execution_jobs FOR INSERT
    WITH CHECK (public.is_staff());
