-- ============================================================================
-- AgentFlow AI - UiPath Orchestrator Job Tracking
-- Migration: 004_uipath_job_tracking.sql
-- ============================================================================

ALTER TABLE public.tickets
    ADD COLUMN IF NOT EXISTS external_job_id TEXT DEFAULT NULL;

CREATE INDEX IF NOT EXISTS idx_tickets_external_job_id ON public.tickets(external_job_id)
    WHERE external_job_id IS NOT NULL;
