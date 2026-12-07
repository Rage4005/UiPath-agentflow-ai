-- ============================================================================
-- AgentFlow AI - Supabase Row Level Security (RLS) Policies
-- Migration: 002_rls_policies.sql
-- ============================================================================

ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tickets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ticket_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ticket_history ENABLE ROW LEVEL SECURITY;

-- Helper function to check if current user is admin/agent
CREATE OR REPLACE FUNCTION public.is_staff()
RETURNS BOOLEAN AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.profiles
        WHERE id = auth.uid() AND role IN ('admin', 'agent')
    );
$$ LANGUAGE sql SECURITY DEFINER STABLE;

-- Profiles policies
DROP POLICY IF EXISTS "Users can view own profile" ON public.profiles;
CREATE POLICY "Users can view own profile"
    ON public.profiles FOR SELECT
    USING (auth.uid() = id OR public.is_staff());

DROP POLICY IF EXISTS "Users can update own profile" ON public.profiles;
CREATE POLICY "Users can update own profile"
    ON public.profiles FOR UPDATE
    USING (auth.uid() = id)
    WITH CHECK (auth.uid() = id);

-- Tickets policies
DROP POLICY IF EXISTS "Customers view own tickets or staff view all" ON public.tickets;
CREATE POLICY "Customers view own tickets or staff view all"
    ON public.tickets FOR SELECT
    USING (customer_id = auth.uid() OR public.is_staff());

DROP POLICY IF EXISTS "Customers create own tickets" ON public.tickets;
CREATE POLICY "Customers create own tickets"
    ON public.tickets FOR INSERT
    WITH CHECK (customer_id = auth.uid() OR public.is_staff());

DROP POLICY IF EXISTS "Staff update tickets" ON public.tickets;
CREATE POLICY "Staff update tickets"
    ON public.tickets FOR UPDATE
    USING (public.is_staff());

-- Ticket messages policies
DROP POLICY IF EXISTS "View non-internal messages on accessible tickets" ON public.ticket_messages;
CREATE POLICY "View non-internal messages on accessible tickets"
    ON public.ticket_messages FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM public.tickets t
            WHERE t.id = ticket_id
              AND (
                  public.is_staff()
                  OR (t.customer_id = auth.uid() AND is_internal_note = FALSE AND is_ai_draft = FALSE)
              )
        )
    );

DROP POLICY IF EXISTS "Insert messages on accessible tickets" ON public.ticket_messages;
CREATE POLICY "Insert messages on accessible tickets"
    ON public.ticket_messages FOR INSERT
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM public.tickets t
            WHERE t.id = ticket_id
              AND (t.customer_id = auth.uid() OR public.is_staff())
        )
    );

-- Ticket history policies
DROP POLICY IF EXISTS "View history on accessible tickets" ON public.ticket_history;
CREATE POLICY "View history on accessible tickets"
    ON public.ticket_history FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM public.tickets t
            WHERE t.id = ticket_id
              AND (t.customer_id = auth.uid() OR public.is_staff())
        )
    );
