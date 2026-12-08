import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  Bot,
  Check,
  CheckCircle2,
  Copy,
  Cpu,
  FolderKanban,
  Inbox,
  Loader2,
  MailWarning,
  PackageCheck,
  PackageX,
  Play,
  RefreshCw,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  User,
  X,
  XCircle,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { api } from '../../lib/api';
import {
  executionHistoryCardClass,
  executionStateHint,
  formatCategory,
  formatDateTime,
  formatExecutionDuration,
  formatLookupStatusLabel,
  formatOutputValue,
  formatRelativeTime,
} from '../../lib/format';
import type {
  AdminMetrics,
  TicketCategory,
  TicketDetail,
  TicketPriority,
  TicketStatus,
  TicketSummary,
  UiPathConnectionStatus,
  UiPathRelease,
} from '../../types';
import {
  ApprovalBadge,
  CategoryBadge,
  EscalatedBadge,
  ExecutionBadge,
  MessagingBadge,
  PriorityBadge,
  StatusBadge,
} from '../ui/Badges';
import { StatCard } from '../ui/StatCard';
import { TicketTimeline } from '../ui/TicketTimeline';

interface AdminDashboardProps {
  activeTab: 'admin_overview' | 'admin_tickets';
  onTabChange: (tab: 'admin_overview' | 'admin_tickets') => void;
}

export const AdminDashboard: React.FC<AdminDashboardProps> = ({ activeTab, onTabChange }) => {
  const { token, health } = useAuth();
  const [metrics, setMetrics] = useState<AdminMetrics | null>(null);
  const [uipathStatus, setUipathStatus] = useState<UiPathConnectionStatus | null>(null);
  const [checkingUiPath, setCheckingUiPath] = useState(false);
  const [tickets, setTickets] = useState<TicketSummary[]>([]);
  const [selectedTicket, setSelectedTicket] = useState<TicketDetail | null>(null);
  const [loading, setLoading] = useState(true);

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<TicketStatus | ''>('');
  const [priorityFilter, setPriorityFilter] = useState<TicketPriority | ''>('');
  const [categoryFilter, setCategoryFilter] = useState<TicketCategory | ''>('');

  // Governance & Inspector state
  const [draftResponse, setDraftResponse] = useState('');
  const [decisionReason, setDecisionReason] = useState('');
  const [resolutionConfirmed, setResolutionConfirmed] = useState(false);
  const [resolutionNote, setResolutionNote] = useState('');
  const [replyText, setReplyText] = useState('');
  const [isInternalNote, setIsInternalNote] = useState(false);
  const [selectedReleaseKey, setSelectedReleaseKey] = useState('');
  const [auditTab, setAuditTab] = useState<'approvals' | 'events'>('approvals');
  const [actionLoading, setActionLoading] = useState(false);
  const [inspectingTicket, setInspectingTicket] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [copiedTracking, setCopiedTracking] = useState(false);
  const [actionBanner, setActionBanner] = useState<{ type: 'error' | 'warning' | 'info'; text: string } | null>(null);

  const checkUiPathHealth = useCallback(async () => {
    if (!token) return;
    setCheckingUiPath(true);
    try {
      const status = await api.adminUiPathHealth(token);
      setUipathStatus(status);
    } catch (err) {
      setActionBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'Unable to check UiPath Orchestrator health.',
      });
    } finally {
      setCheckingUiPath(false);
    }
  }, [token]);

  const loadData = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setLoadError(null);
    try {
      const [metricsData, ticketList, uiStatus] = await Promise.all([
        api.adminMetrics(token),
        api.adminListTickets(token, {
          status: statusFilter,
          priority: priorityFilter,
          category: categoryFilter,
          search,
        }),
        api.adminUiPathHealth(token).catch(() => null),
      ]);
      setMetrics(metricsData);
      setTickets(ticketList);
      if (uiStatus) setUipathStatus(uiStatus);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : 'Unable to load admin operations data.');
    } finally {
      setLoading(false);
    }
  }, [token, statusFilter, priorityFilter, categoryFilter, search]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Bounded polling while selected ticket has an active QUEUED or RUNNING external job
  useEffect(() => {
    if (!token || !selectedTicket || !selectedTicket.external_job_id) return;
    if (selectedTicket.execution_status !== 'QUEUED' && selectedTicket.execution_status !== 'RUNNING') {
      return;
    }

    let polls = 0;
    const maxPolls = 24; // bounded (max 2 minutes at 5s interval)
    const ticketId = selectedTicket.id;

    const timer = window.setInterval(async () => {
      polls += 1;
      if (polls > maxPolls) {
        window.clearInterval(timer);
        return;
      }
      try {
        const synced = await api.adminSyncExecution(token, ticketId);
        setSelectedTicket((prev) => (prev && prev.id === ticketId ? synced : prev));
        if (synced.execution_status !== 'QUEUED' && synced.execution_status !== 'RUNNING') {
          window.clearInterval(timer);
          loadData();
        }
      } catch {
        window.clearInterval(timer);
      }
    }, 5000);

    return () => window.clearInterval(timer);
  }, [token, selectedTicket?.id, selectedTicket?.execution_status, selectedTicket?.external_job_id, loadData]);

  const resolveDefaultReleaseKey = useCallback(
    (ticket: TicketDetail, releases: UiPathRelease[]): string => {
      const targetName =
        ticket.category === 'ORDER_STATUS'
          ? 'AgentFlow_OrderStatusLookup.process.RPA.Workflow'
          : 'AgentFlow_TicketProcessor';
      const targetLower = targetName.toLowerCase();

      const parseVer = (v: string | null): number[] =>
        (v || '0')
          .split('.')
          .map((seg) => Number.parseInt(seg.replace(/\D/g, ''), 10) || 0);
      const cmpVerDesc = (a: number[], b: number[]): number => {
        const len = Math.max(a.length, b.length);
        for (let i = 0; i < len; i += 1) {
          const diff = (b[i] || 0) - (a[i] || 0);
          if (diff !== 0) return diff;
        }
        return 0;
      };

      const candidates = releases
        .map((r) => {
          const rName = r.name.trim().toLowerCase();
          const pKey = (r.process_key || '').trim().toLowerCase();
          let tier = 0;
          if (rName === targetLower) tier = 3;
          else if (pKey === targetLower) tier = 2;
          else if (
            rName.startsWith(`${targetLower}_`) ||
            rName.startsWith(`${targetLower}-`) ||
            rName.startsWith(`${targetLower}.`) ||
            pKey.startsWith(`${targetLower}.`)
          ) {
            tier = 1;
          }
          return { r, tier };
        })
        .filter((item) => item.tier > 0)
        .sort((a, b) => {
          if (b.tier !== a.tier) return b.tier - a.tier;
          const vDiff = cmpVerDesc(parseVer(a.r.process_version), parseVer(b.r.process_version));
          if (vDiff !== 0) return vDiff;
          return Number(b.r.id || 0) - Number(a.r.id || 0);
        });

      if (candidates.length > 0) return candidates[0].r.key;
      const latestReleaseKey = ticket.execution_jobs?.[0]?.release_key || '';
      if (latestReleaseKey) return latestReleaseKey;
      if (releases.length === 1) return releases[0].key;
      return '';
    },
    [],
  );

  useEffect(() => {
    if (!selectedTicket || !uipathStatus?.releases?.length || selectedReleaseKey) return;
    const resolved = resolveDefaultReleaseKey(selectedTicket, uipathStatus.releases);
    if (resolved) {
      setSelectedReleaseKey(resolved);
    }
  }, [selectedTicket, uipathStatus, selectedReleaseKey, resolveDefaultReleaseKey]);

  const inspectTicket = async (ticketId: string) => {
    if (!token) return;
    setActionBanner(null);
    setInspectingTicket(true);
    setCopiedTracking(false);
    try {
      const detail = await api.getTicket(token, ticketId);
      setSelectedTicket(detail);
      setDraftResponse(detail.approved_response || detail.suggested_response || '');
      setDecisionReason('');
      setResolutionConfirmed(detail.resolution_confirmed);
      setResolutionNote(detail.resolution_note || '');
      setSelectedReleaseKey(resolveDefaultReleaseKey(detail, uipathStatus?.releases || []));
      onTabChange('admin_tickets');
    } catch (err) {
      setActionBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'Unable to load ticket details.',
      });
    } finally {
      setInspectingTicket(false);
    }
  };

  const handleCopyTracking = async (trackingValue: string) => {
    try {
      await navigator.clipboard.writeText(trackingValue);
      setCopiedTracking(true);
      window.setTimeout(() => setCopiedTracking(false), 2000);
    } catch {
      // Clipboard API unavailable in restricted contexts
    }
  };

  const resetQueueFilters = () => {
    setSearch('');
    setStatusFilter('');
    setPriorityFilter('');
    setCategoryFilter('');
  };

  const handleStatusOrPriorityChange = async (updates: {
    status?: TicketStatus;
    priority?: TicketPriority;
    category?: TicketCategory;
  }) => {
    if (!token || !selectedTicket) return;
    setActionBanner(null);

    if (updates.status === 'RESOLVED' && !resolutionConfirmed) {
      setActionBanner({
        type: 'warning',
        text: 'Resolution blocked: check "Confirm issue is verified as resolved" in the Human Approval section before resolving.',
      });
      return;
    }

    setActionLoading(true);
    try {
      const updated = await api.adminUpdateTicket(token, selectedTicket.id, {
        ...updates,
        resolution_confirmed: updates.status === 'RESOLVED' ? resolutionConfirmed : false,
        resolution_note: updates.status === 'RESOLVED' ? resolutionNote : undefined,
      });
      setSelectedTicket(updated);
      loadData();
    } catch (err) {
      setActionBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'Unable to update ticket.',
      });
    } finally {
      setActionLoading(false);
    }
  };

  const handleApprove = async (resolveTicket: boolean) => {
    if (!token || !selectedTicket) return;
    setActionBanner(null);

    if (resolveTicket && !resolutionConfirmed) {
      setActionBanner({
        type: 'warning',
        text: 'Explicit resolution confirmation is required before resolving a ticket.',
      });
      return;
    }

    setActionLoading(true);
    try {
      const updated = await api.adminApproveTicket(token, selectedTicket.id, {
        response_text: draftResponse,
        reason: decisionReason.trim() || undefined,
        resolve_ticket: resolveTicket,
        resolution_confirmed: resolveTicket ? resolutionConfirmed : false,
        resolution_note: resolveTicket ? resolutionNote.trim() || undefined : undefined,
      });
      setSelectedTicket(updated);
      if (updated.messaging_status === 'APPROVED_NOT_SENT') {
        setActionBanner({
          type: 'warning',
          text: 'Response approved and logged, but NOT sent to the customer because no external messaging integration is configured.',
        });
      } else if (updated.messaging_status === 'FAILED') {
        setActionBanner({
          type: 'error',
          text: updated.execution_result || 'Response approved, but messaging delivery failed.',
        });
      } else {
        setActionBanner({
          type: 'info',
          text: 'Response approved and delivered via configured messaging integration. External execution remains separate (APPROVED).',
        });
      }
      loadData();
    } catch (err) {
      setActionBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'Approval failed.',
      });
    } finally {
      setActionLoading(false);
    }
  };

  const handleReject = async () => {
    if (!token || !selectedTicket) return;
    setActionBanner(null);
    setActionLoading(true);
    try {
      const updated = await api.adminRejectTicket(token, selectedTicket.id, {
        reason: decisionReason.trim() || 'AI draft rejected by administrator',
      });
      setSelectedTicket(updated);
      setActionBanner({
        type: 'info',
        text: 'AI draft rejected and recorded in audit history. Nothing was sent to the customer.',
      });
      loadData();
    } catch (err) {
      setActionBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'Rejection failed.',
      });
    } finally {
      setActionLoading(false);
    }
  };

  const handleDispatchExecution = async (allowRetry = false) => {
    if (!token || !selectedTicket) return;
    setActionBanner(null);
    setActionLoading(true);
    try {
      const actionName =
        selectedTicket.category === 'ORDER_STATUS' ? 'order_status_lookup' : 'dispatch_automation';
      const updated = await api.adminExecuteTicket(token, selectedTicket.id, {
        action: actionName,
        release_key: selectedReleaseKey || undefined,
        allow_retry: allowRetry,
      });
      setSelectedTicket(updated);
      if (updated.execution_status === 'FAILED') {
        setActionBanner({
          type: 'error',
          text: updated.execution_result || 'External execution failed.',
        });
      } else {
        setActionBanner({
          type: 'info',
          text: updated.execution_result || `Execution updated to ${updated.execution_status}.`,
        });
      }
      loadData();
    } catch (err) {
      setActionBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'Execution dispatch failed.',
      });
    } finally {
      setActionLoading(false);
    }
  };

  const handleCancelExecution = async () => {
    if (!token || !selectedTicket) return;
    setActionBanner(null);
    setActionLoading(true);
    try {
      const updated = await api.adminCancelExecution(token, selectedTicket.id);
      setSelectedTicket(updated);
      setActionBanner({
        type: 'info',
        text: updated.execution_result || 'Execution cancellation recorded.',
      });
      loadData();
    } catch (err) {
      setActionBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'Unable to cancel execution.',
      });
    } finally {
      setActionLoading(false);
    }
  };

  const handleSyncExecution = async () => {
    if (!token || !selectedTicket) return;
    setActionBanner(null);
    setActionLoading(true);
    try {
      const updated = await api.adminSyncExecution(token, selectedTicket.id);
      setSelectedTicket(updated);
      setActionBanner({
        type: updated.execution_status === 'FAILED' ? 'error' : 'info',
        text: updated.execution_result || `Execution synced: ${updated.execution_status}`,
      });
      loadData();
    } catch (err) {
      setActionBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'Unable to sync UiPath job status.',
      });
    } finally {
      setActionLoading(false);
    }
  };

  const handleAddMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !selectedTicket || !replyText.trim()) return;
    setActionLoading(true);
    setActionBanner(null);
    try {
      await api.addMessage(token, selectedTicket.id, replyText.trim(), isInternalNote);
      setReplyText('');
      const refreshed = await api.getTicket(token, selectedTicket.id);
      setSelectedTicket(refreshed);
      loadData();
    } catch (err) {
      setActionBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'Unable to post message.',
      });
    } finally {
      setActionLoading(false);
    }
  };

  if (!token) return null;

  const totalForPct = Math.max(metrics?.total_tickets || 1, 1);
  const hasActiveFilters = Boolean(search || statusFilter || priorityFilter || categoryFilter);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">
            {activeTab === 'admin_overview' ? 'Operations Overview' : 'Ticket Management & Governance'}
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Monitor AI-triaged requests, enforce human-in-the-loop approvals, and track external execution states.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          {metrics && metrics.approval_queue_count > 0 && (
            <button
              onClick={() => {
                setStatusFilter('PENDING_APPROVAL');
                onTabChange('admin_tickets');
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-violet-500/40 bg-violet-500/15 px-3 py-2 text-xs font-semibold text-violet-200 hover:bg-violet-500/25"
            >
              <ShieldAlert className="h-3.5 w-3.5 text-violet-300" />
              {metrics.approval_queue_count} Pending Approval
            </button>
          )}
          <button
            type="button"
            onClick={loadData}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-navy-900 px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-navy-800 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {loadError && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 text-rose-300" />
            <span>{loadError}</span>
          </div>
          <button
            type="button"
            onClick={loadData}
            className="rounded-lg border border-rose-400/40 bg-rose-500/15 px-2.5 py-1 font-medium text-rose-100 hover:bg-rose-500/25"
          >
            Retry
          </button>
        </div>
      )}

      {/* Overview Mode */}
      {activeTab === 'admin_overview' && loading && !metrics && (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {[0, 1, 2, 3].map((slot) => (
              <div
                key={slot}
                className="h-32 animate-pulse rounded-xl border border-slate-800/80 bg-navy-900/75 p-5"
              />
            ))}
          </div>
          <div className="grid gap-6 lg:grid-cols-12">
            <div className="h-80 animate-pulse rounded-2xl border border-slate-800/80 bg-navy-900/75 lg:col-span-5" />
            <div className="h-80 animate-pulse rounded-2xl border border-slate-800/80 bg-navy-900/75 lg:col-span-7" />
          </div>
        </div>
      )}

      {activeTab === 'admin_overview' && metrics && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="Total Tickets"
              value={metrics.total_tickets}
              sublabel={`${metrics.in_progress_tickets} actively in progress`}
              hint="View all tickets →"
              icon={<FolderKanban className="h-5 w-5" />}
              accent="blue"
              onClick={() => {
                resetQueueFilters();
                onTabChange('admin_tickets');
              }}
            />
            <StatCard
              label="Open Queue"
              value={metrics.open_tickets}
              sublabel={`${metrics.high_priority_tickets} total high priority`}
              hint="Filter open queue →"
              icon={<Inbox className="h-5 w-5" />}
              accent="amber"
              onClick={() => {
                resetQueueFilters();
                setStatusFilter('OPEN');
                onTabChange('admin_tickets');
              }}
            />
            <StatCard
              label="Pending Approval"
              value={metrics.pending_approval_tickets}
              sublabel={
                metrics.approval_queue_count > 0
                  ? `${metrics.approval_queue_count} awaiting human review`
                  : 'No requests awaiting approval'
              }
              hint="Open approval queue →"
              icon={<ShieldAlert className="h-5 w-5" />}
              accent="violet"
              highlight={metrics.pending_approval_tickets > 0}
              onClick={() => {
                resetQueueFilters();
                setStatusFilter('PENDING_APPROVAL');
                onTabChange('admin_tickets');
              }}
            />
            <StatCard
              label="Resolved & Closed"
              value={metrics.resolved_tickets + metrics.closed_tickets}
              sublabel={`${metrics.resolved_tickets} resolved • ${metrics.closed_tickets} closed`}
              hint="View resolved cases →"
              icon={<CheckCircle2 className="h-5 w-5" />}
              accent="emerald"
              onClick={() => {
                resetQueueFilters();
                setStatusFilter('RESOLVED');
                onTabChange('admin_tickets');
              }}
            />
          </div>

          <div className="grid gap-6 lg:grid-cols-12">
            <div className="space-y-6 lg:col-span-5">
              <div className="rounded-2xl border border-slate-800/90 bg-navy-900/90 p-5">
                <h2 className="text-sm font-semibold text-white">Priority Distribution</h2>
                <p className="mt-0.5 text-xs text-slate-400">AI-assigned severity across all tickets</p>
                <div className="mt-5 space-y-4">
                  {metrics.priority_distribution.map((item) => {
                    const pct = Math.round((item.count / totalForPct) * 100);
                    const barColor =
                      item.priority === 'HIGH'
                        ? 'bg-rose-500'
                        : item.priority === 'MEDIUM'
                          ? 'bg-amber-500'
                          : 'bg-sky-500';
                    return (
                      <div key={item.priority} className="space-y-1.5">
                        <div className="flex items-center justify-between text-xs">
                          <PriorityBadge priority={item.priority} />
                          <span className="font-mono text-slate-300">
                            {item.count} <span className="text-slate-500">({pct}%)</span>
                          </span>
                        </div>
                        <div className="h-2 overflow-hidden rounded-full bg-navy-950">
                          <div
                            className={`h-full rounded-full transition-all ${barColor}`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="rounded-2xl border border-slate-800/90 bg-navy-900/90 p-5">
                <h2 className="text-sm font-semibold text-white">Category Breakdown</h2>
                <p className="mt-0.5 text-xs text-slate-400">Request classification volume</p>
                <div className="mt-4 space-y-3">
                  {metrics.category_distribution.map((item) => {
                    const pct = Math.round((item.count / totalForPct) * 100);
                    return (
                      <div key={item.category} className="flex items-center justify-between gap-3 text-xs">
                        <span className="text-slate-300">{formatCategory(item.category)}</span>
                        <div className="flex items-center gap-3">
                          <div className="h-1.5 w-24 overflow-hidden rounded-full bg-navy-950">
                            <div
                              className="h-full rounded-full bg-gradient-to-r from-blue-500 to-violet-500"
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                          <span className="w-6 text-right font-mono text-slate-200">{item.count}</span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="rounded-2xl border border-slate-800/90 bg-navy-900/90 p-5 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-white">UiPath Orchestrator Health</h2>
                    <p className="mt-0.5 text-xs text-slate-400">
                      OAuth 2.0 ({uipathStatus?.token_scope || 'OR.Execution OR.Jobs'}) folder verification
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={checkUiPathHealth}
                    disabled={checkingUiPath}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-navy-950 px-2.5 py-1.5 text-[11px] font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50"
                  >
                    <RefreshCw className={`h-3 w-3 ${checkingUiPath ? 'animate-spin' : ''}`} />
                    Verify
                  </button>
                </div>

                {uipathStatus ? (
                  <div className="space-y-2.5 text-xs">
                    <div className="grid grid-cols-2 gap-2">
                      <div className="rounded-lg border border-slate-800 bg-navy-950/75 px-3 py-2">
                        <span className="text-[11px] text-slate-400">OAuth Authentication</span>
                        <p
                          className={`mt-0.5 font-mono font-semibold ${
                            uipathStatus.token_acquired
                              ? 'text-emerald-300'
                              : uipathStatus.configured
                                ? 'text-rose-300'
                                : 'text-amber-300'
                          }`}
                        >
                          {uipathStatus.token_acquired
                            ? 'Authenticated'
                            : uipathStatus.configured
                              ? 'Auth Failed'
                              : 'Not Configured'}
                        </p>
                      </div>
                      <div className="rounded-lg border border-slate-800 bg-navy-950/75 px-3 py-2">
                        <span className="text-[11px] text-slate-400">Orchestrator</span>
                        <p
                          className={`mt-0.5 font-mono font-semibold ${
                            uipathStatus.connected
                              ? 'text-emerald-300'
                              : uipathStatus.configured
                                ? 'text-rose-300'
                                : 'text-amber-300'
                          }`}
                        >
                          {uipathStatus.connected
                            ? 'Connected'
                            : uipathStatus.configured
                              ? 'Error'
                              : 'Not Configured'}
                        </p>
                      </div>
                      <div className="rounded-lg border border-slate-800 bg-navy-950/75 px-3 py-2">
                        <span className="text-[11px] text-slate-400">Connected Tenant</span>
                        <p className="mt-0.5 truncate font-mono text-slate-200">
                          {uipathStatus.organization_name && uipathStatus.tenant_name
                            ? `${uipathStatus.organization_name} / ${uipathStatus.tenant_name}`
                            : 'Not set'}
                        </p>
                      </div>
                      <div className="rounded-lg border border-slate-800 bg-navy-950/75 px-3 py-2">
                        <span className="text-[11px] text-slate-400">Connected Folder</span>
                        <p className="mt-0.5 truncate font-mono text-slate-200">
                          {uipathStatus.folder_name || (uipathStatus.folder_configured ? 'Configured' : 'Not set')}
                        </p>
                      </div>
                      <div className="rounded-lg border border-slate-800 bg-navy-950/75 px-3 py-2">
                        <span className="text-[11px] text-slate-400">Processes / Releases</span>
                        <p className="mt-0.5 font-mono font-semibold text-slate-200">
                          {uipathStatus.releases_count}
                        </p>
                      </div>
                      <div className="rounded-lg border border-slate-800 bg-navy-950/75 px-3 py-2">
                        <span className="text-[11px] text-slate-400">Last Successful Sync</span>
                        <p className="mt-0.5 truncate font-mono text-slate-200">
                          {uipathStatus.last_synced_at
                            ? formatDateTime(uipathStatus.last_synced_at)
                            : 'Never'}
                        </p>
                      </div>
                    </div>

                    {uipathStatus.error && (
                      <p className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-[11px] text-rose-200">
                        {uipathStatus.error}
                      </p>
                    )}

                    {uipathStatus.connected && uipathStatus.releases_count === 0 && (
                      <div className="rounded-lg border border-slate-800 bg-navy-950/60 px-3 py-2 text-[11px] text-slate-300">
                        0 processes deployed in{' '}
                        <span className="font-mono text-slate-100">
                          {uipathStatus.folder_name || 'the target folder'}
                        </span>
                        . Folder is connected and ready for process deployment.
                      </div>
                    )}

                    {uipathStatus.releases.length > 0 && (
                      <div className="space-y-1">
                        <p className="text-[11px] text-slate-400">Discovered Folder Processes:</p>
                        <div className="max-h-28 space-y-1 overflow-y-auto">
                          {uipathStatus.releases.map((rel) => (
                            <div
                              key={rel.key}
                              className="flex items-center justify-between gap-2 rounded border border-slate-800/80 bg-navy-950/60 px-2.5 py-1.5 text-[11px]"
                            >
                              <div className="min-w-0">
                                <span className="font-medium text-slate-200">{rel.name}</span>
                                <span className="ml-2 font-mono text-[10px] text-slate-500">{rel.key}</span>
                              </div>
                              <span className="shrink-0 font-mono text-slate-400">
                                v{rel.process_version || '?'}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                ) : (
                  <p className="text-xs text-slate-500">Click Verify to check Orchestrator connectivity.</p>
                )}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-800/90 bg-navy-900/90 p-5 lg:col-span-7">
              <div className="flex items-center justify-between border-b border-slate-800 pb-4">
                <div className="flex items-center gap-2">
                  <Activity className="h-4 w-4 text-blue-400" />
                  <h2 className="text-sm font-semibold text-white">Recent Customer & System Activity</h2>
                </div>
                <button
                  onClick={() => onTabChange('admin_tickets')}
                  className="text-xs font-medium text-blue-400 hover:text-blue-300"
                >
                  Open Ticket Queue →
                </button>
              </div>
              <div className="mt-4 space-y-2.5 max-h-[420px] overflow-y-auto pr-1">
                {metrics.recent_activity.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-slate-800 p-8 text-center text-xs text-slate-400">
                    No customer or system events recorded yet.
                  </div>
                ) : (
                  metrics.recent_activity.map((act) => (
                    <button
                      key={act.id}
                      type="button"
                      onClick={() => inspectTicket(act.ticket_id)}
                      className="flex w-full items-start justify-between gap-3 rounded-xl border border-slate-800/80 bg-navy-950/60 p-3 text-left transition hover:border-slate-700 hover:bg-navy-950"
                    >
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs font-semibold text-blue-300">
                            {act.ticket_number}
                          </span>
                          <span className="rounded bg-navy-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                            {act.event_type.replace(/_/g, ' ')}
                          </span>
                        </div>
                        <p className="truncate text-xs font-medium text-slate-200">{act.subject}</p>
                        <p className="text-[11px] text-slate-400">
                          {act.actor_name}
                          {act.new_value ? ` → ${act.new_value}` : ''}
                        </p>
                      </div>
                      <span className="shrink-0 text-[11px] text-slate-500">
                        {formatRelativeTime(act.created_at)}
                      </span>
                    </button>
                  ))
                )}
              </div>
            </div>
          </div>
        </>
      )}

      {/* Ticket Management & 7-Section Inspector */}
      {activeTab === 'admin_tickets' && (
        <div className="grid gap-6 lg:grid-cols-12">
          {/* Left Queue (hidden on small screens while inspecting a ticket) */}
          <div className={`space-y-3 lg:col-span-4 ${selectedTicket ? 'hidden lg:block' : 'block'}`}>
            <div className="rounded-xl border border-slate-800 bg-navy-900/90 p-3 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Queue ({tickets.length})
                </span>
                {hasActiveFilters && (
                  <button
                    type="button"
                    onClick={resetQueueFilters}
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-blue-400 hover:text-blue-300"
                  >
                    <X className="h-3 w-3" />
                    Clear filters
                  </button>
                )}
              </div>

              {/* Quick Approval & Triage Chips */}
              <div className="flex flex-wrap gap-1.5">
                <button
                  type="button"
                  onClick={resetQueueFilters}
                  className={`rounded-md border px-2 py-1 text-[11px] font-medium transition ${
                    !hasActiveFilters
                      ? 'border-blue-500/40 bg-blue-500/15 text-blue-200'
                      : 'border-slate-800 bg-navy-950 text-slate-400 hover:text-slate-200'
                  }`}
                >
                  All
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setStatusFilter(statusFilter === 'PENDING_APPROVAL' ? '' : 'PENDING_APPROVAL');
                  }}
                  className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-medium transition ${
                    statusFilter === 'PENDING_APPROVAL'
                      ? 'border-violet-500/45 bg-violet-500/20 text-violet-200'
                      : 'border-slate-800 bg-navy-950 text-slate-300 hover:border-violet-500/35'
                  }`}
                >
                  <ShieldAlert className="h-3 w-3 text-violet-300" />
                  Approval Queue
                  {metrics && metrics.approval_queue_count > 0 && (
                    <span className="rounded bg-violet-500/30 px-1 font-mono text-[10px] text-violet-100">
                      {metrics.approval_queue_count}
                    </span>
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => setCategoryFilter(categoryFilter === 'ORDER_STATUS' ? '' : 'ORDER_STATUS')}
                  className={`rounded-md border px-2 py-1 text-[11px] font-medium transition ${
                    categoryFilter === 'ORDER_STATUS'
                      ? 'border-sky-500/45 bg-sky-500/20 text-sky-200'
                      : 'border-slate-800 bg-navy-950 text-slate-400 hover:text-slate-200'
                  }`}
                >
                  Order Lookup
                </button>
                <button
                  type="button"
                  onClick={() => setPriorityFilter(priorityFilter === 'HIGH' ? '' : 'HIGH')}
                  className={`rounded-md border px-2 py-1 text-[11px] font-medium transition ${
                    priorityFilter === 'HIGH'
                      ? 'border-rose-500/45 bg-rose-500/20 text-rose-200'
                      : 'border-slate-800 bg-navy-950 text-slate-400 hover:text-slate-200'
                  }`}
                >
                  High Priority
                </button>
              </div>

              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search ticket #, customer, subject..."
                  className="w-full rounded-lg border border-slate-800 bg-navy-950 py-2 pl-9 pr-3 text-xs text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none"
                />
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value as TicketStatus | '')}
                  className="rounded-lg border border-slate-800 bg-navy-950 px-2 py-1.5 text-[11px] text-slate-200 focus:border-blue-500 focus:outline-none"
                >
                  <option value="">All Status</option>
                  <option value="PENDING_APPROVAL">Pending Approval</option>
                  <option value="OPEN">Open</option>
                  <option value="IN_PROGRESS">In Progress</option>
                  <option value="RESOLVED">Resolved</option>
                  <option value="CLOSED">Closed</option>
                </select>
                <select
                  value={priorityFilter}
                  onChange={(e) => setPriorityFilter(e.target.value as TicketPriority | '')}
                  className="rounded-lg border border-slate-800 bg-navy-950 px-2 py-1.5 text-[11px] text-slate-200 focus:border-blue-500 focus:outline-none"
                >
                  <option value="">All Priority</option>
                  <option value="HIGH">High</option>
                  <option value="MEDIUM">Medium</option>
                  <option value="LOW">Low</option>
                </select>
                <select
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value as TicketCategory | '')}
                  className="rounded-lg border border-slate-800 bg-navy-950 px-2 py-1.5 text-[11px] text-slate-200 focus:border-blue-500 focus:outline-none"
                >
                  <option value="">All Categories</option>
                  <option value="ORDER_STATUS">Order Status</option>
                  <option value="REFUND_REQUEST">Refund</option>
                  <option value="TECHNICAL_ISSUE">Technical</option>
                  <option value="PRODUCT_QUESTION">Product</option>
                  <option value="GENERAL_ENQUIRY">General</option>
                </select>
              </div>
            </div>

            <div className="space-y-2.5 max-h-[760px] overflow-y-auto pr-1">
              {loading ? (
                <div className="space-y-2.5">
                  {[0, 1, 2, 3].map((slot) => (
                    <div
                      key={slot}
                      className="h-28 animate-pulse rounded-xl border border-slate-800/80 bg-navy-900/70 p-4"
                    />
                  ))}
                </div>
              ) : tickets.length === 0 ? (
                <div className="rounded-xl border border-dashed border-slate-800 bg-navy-900/40 p-8 text-center text-xs text-slate-400 space-y-2.5">
                  <p>No tickets match your current filters.</p>
                  {hasActiveFilters && (
                    <button
                      type="button"
                      onClick={resetQueueFilters}
                      className="rounded-lg border border-slate-700 bg-navy-900 px-3 py-1.5 text-[11px] font-medium text-blue-300 hover:bg-navy-800"
                    >
                      Reset Filters
                    </button>
                  )}
                </div>
              ) : (
                tickets.map((t) => {
                  const selected = selectedTicket?.id === t.id;
                  const needsHumanReview = t.approval_status === 'PENDING';
                  const leftBorder = selected
                    ? 'border-l-blue-400'
                    : needsHumanReview
                      ? 'border-l-violet-400'
                      : t.escalated
                        ? 'border-l-rose-400'
                        : t.execution_status === 'SUCCEEDED'
                          ? 'border-l-emerald-400'
                          : 'border-l-slate-700';

                  return (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => inspectTicket(t.id)}
                      className={`w-full rounded-xl border border-l-4 p-3.5 text-left transition ${leftBorder} ${
                        selected
                          ? 'border-blue-500/60 bg-navy-850 ring-1 ring-blue-500/30'
                          : needsHumanReview
                            ? 'border-slate-800/90 bg-violet-950/10 hover:border-violet-500/45'
                            : 'border-slate-800/90 bg-navy-900/80 hover:border-slate-700'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-mono text-xs font-semibold text-blue-300">
                            {t.ticket_number}
                          </span>
                          {t.order_reference && (
                            <span className="rounded border border-sky-500/30 bg-sky-500/10 px-1.5 py-0.5 font-mono text-[10px] text-sky-200">
                              {t.order_reference}
                            </span>
                          )}
                        </div>
                        <span className="shrink-0 text-[11px] text-slate-500">
                          {formatRelativeTime(t.created_at)}
                        </span>
                      </div>
                      <p className="mt-1 line-clamp-1 text-sm font-medium text-white">{t.subject}</p>
                      <p className="mt-0.5 truncate text-[11px] text-slate-400">
                        {t.customer_name} • {t.customer_email}
                      </p>
                      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                        <StatusBadge status={t.status} />
                        {t.approval_status === 'PENDING' && <ApprovalBadge approvalStatus={t.approval_status} />}
                        <PriorityBadge priority={t.priority} />
                        <EscalatedBadge escalated={t.escalated} />
                        <ExecutionBadge status={t.execution_status} />
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          </div>

          {/* Right 7-Section Ticket Inspector */}
          <div className={`lg:col-span-8 ${!selectedTicket ? 'hidden lg:block' : 'block'}`}>
            {inspectingTicket && !selectedTicket ? (
              <div className="flex min-h-[560px] flex-col items-center justify-center rounded-2xl border border-slate-800 bg-navy-900/70 p-10 text-center">
                <Loader2 className="h-8 w-8 animate-spin text-blue-400" />
                <p className="mt-3 text-xs font-medium text-slate-300">Loading ticket details...</p>
              </div>
            ) : !selectedTicket ? (
              <div className="flex h-full min-h-[560px] flex-col items-center justify-center rounded-2xl border border-dashed border-slate-800 bg-navy-900/40 p-10 text-center">
                <ShieldCheck className="h-10 w-10 text-slate-600" />
                <p className="mt-3 text-sm font-medium text-slate-300">Select a ticket to inspect</p>
                <p className="mt-1 max-w-sm text-xs text-slate-500">
                  Review customer details, AI triage analysis, original vs edited drafts, human approval
                  controls, external execution state, and immutable audit logs.
                </p>
              </div>
            ) : (
              <div className="space-y-4">
                <div className="flex items-center justify-between gap-2 lg:hidden">
                  <button
                    type="button"
                    onClick={() => setSelectedTicket(null)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-navy-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-navy-800"
                  >
                    <ArrowLeft className="h-3.5 w-3.5" />
                    Back to Ticket Queue
                  </button>
                  {inspectingTicket && <Loader2 className="h-4 w-4 animate-spin text-blue-400" />}
                </div>
                {actionBanner && (
                  <div
                    className={`flex items-start gap-2.5 rounded-xl border px-4 py-3 text-xs ${
                      actionBanner.type === 'error'
                        ? 'border-rose-500/40 bg-rose-500/10 text-rose-200'
                        : actionBanner.type === 'warning'
                          ? 'border-amber-500/40 bg-amber-500/10 text-amber-200'
                          : 'border-blue-500/40 bg-blue-500/10 text-blue-200'
                    }`}
                  >
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                    <span>{actionBanner.text}</span>
                  </div>
                )}

                {/* SECTION 1: Customer Information */}
                <section className="rounded-2xl border border-slate-800 bg-navy-900/95 p-5 shadow-lg">
                  <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-800 pb-4">
                    <div>
                      <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                        1. Customer Information
                      </p>
                      <div className="mt-1.5 flex flex-wrap items-center gap-2">
                        <span className="font-mono text-sm font-semibold text-blue-300">
                          {selectedTicket.ticket_number}
                        </span>
                        <StatusBadge status={selectedTicket.status} />
                        <PriorityBadge priority={selectedTicket.priority} />
                        <EscalatedBadge escalated={selectedTicket.escalated} />
                        <ApprovalBadge approvalStatus={selectedTicket.approval_status} />
                      </div>
                      <h2 className="mt-2 text-lg font-semibold text-white">{selectedTicket.subject}</h2>
                    </div>

                    <div className="flex flex-wrap gap-2">
                      <select
                        disabled={actionLoading}
                        value={selectedTicket.status}
                        onChange={(e) =>
                          handleStatusOrPriorityChange({ status: e.target.value as TicketStatus })
                        }
                        className="rounded-lg border border-slate-700 bg-navy-950 px-2.5 py-1.5 text-xs text-white focus:border-blue-500 focus:outline-none"
                      >
                        <option value="OPEN">Status: Open</option>
                        <option value="PENDING_APPROVAL">Status: Pending Approval</option>
                        <option value="IN_PROGRESS">Status: In Progress</option>
                        <option value="RESOLVED">Status: Resolved</option>
                        <option value="CLOSED">Status: Closed</option>
                      </select>
                      <select
                        disabled={actionLoading}
                        value={selectedTicket.priority}
                        onChange={(e) =>
                          handleStatusOrPriorityChange({ priority: e.target.value as TicketPriority })
                        }
                        className="rounded-lg border border-slate-700 bg-navy-950 px-2.5 py-1.5 text-xs text-white focus:border-blue-500 focus:outline-none"
                      >
                        <option value="LOW">Priority: LOW</option>
                        <option value="MEDIUM">Priority: MEDIUM</option>
                        <option value="HIGH">Priority: HIGH</option>
                      </select>
                    </div>
                  </div>

                  <div className="mt-4 grid gap-3 text-xs sm:grid-cols-3">
                    <div className="rounded-lg border border-slate-800/80 bg-navy-950/60 p-3">
                      <span className="flex items-center gap-1.5 text-slate-400">
                        <User className="h-3.5 w-3.5" /> Customer
                      </span>
                      <p className="mt-1 font-medium text-white">{selectedTicket.customer_name}</p>
                      <p className="text-slate-400">{selectedTicket.customer_email}</p>
                    </div>
                    <div className="rounded-lg border border-slate-800/80 bg-navy-950/60 p-3">
                      <span className="text-slate-400">Order Reference</span>
                      <p className="mt-1 font-mono font-medium text-blue-300">
                        {selectedTicket.order_reference || 'N/A'}
                      </p>
                    </div>
                    <div className="rounded-lg border border-slate-800/80 bg-navy-950/60 p-3">
                      <span className="text-slate-400">Timestamps</span>
                      <p className="mt-1 text-slate-200">Created: {formatDateTime(selectedTicket.created_at)}</p>
                      <p className="text-slate-400">Updated: {formatDateTime(selectedTicket.updated_at)}</p>
                    </div>
                  </div>
                </section>

                {/* SECTION 2: AI Triage Analysis */}
                <section className="rounded-2xl border border-blue-500/25 bg-navy-900/95 p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-blue-300">
                      <Bot className="h-3.5 w-3.5" />
                      2. AI Triage Analysis ({selectedTicket.ai_provider})
                    </p>
                    <div className="flex items-center gap-2">
                      <CategoryBadge category={selectedTicket.category} />
                      <span className="font-mono text-[11px] text-slate-400">
                        Confidence: {Math.round(selectedTicket.ai_confidence * 100)}%
                      </span>
                    </div>
                  </div>
                  <p className="text-xs leading-relaxed text-slate-300">{selectedTicket.ai_reasoning}</p>
                  {selectedTicket.approval_reason && (
                    <div className="flex items-start gap-2 rounded-lg border border-violet-500/35 bg-violet-500/10 px-3 py-2 text-xs text-violet-200">
                      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-violet-300" />
                      <span>
                        <strong>Policy Guardrail:</strong> {selectedTicket.approval_reason}
                      </span>
                    </div>
                  )}
                </section>

                {/* SECTION 3: AI-Generated Response (Immutable Original Draft) */}
                <section className="rounded-2xl border border-slate-800 bg-navy-900/95 p-5 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      3. AI-Generated Response (Original Preserved Draft)
                    </p>
                    <span className="rounded bg-navy-800 px-2 py-0.5 font-mono text-[10px] text-slate-400">
                      Read-only original
                    </span>
                  </div>
                  <div className="rounded-xl border border-slate-800 bg-navy-950/90 p-3.5 text-xs leading-relaxed text-slate-200 whitespace-pre-wrap">
                    {selectedTicket.suggested_response}
                  </div>
                </section>

                {/* SECTION 4: Human Approval */}
                <section className="rounded-2xl border border-violet-500/35 bg-navy-900/95 p-5 space-y-3.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-violet-200">
                      4. Human Approval & Governance Controls
                    </p>
                    <ApprovalBadge approvalStatus={selectedTicket.approval_status} />
                  </div>

                  <div>
                    <label className="mb-1.5 block text-xs font-medium text-slate-300">
                      Edit Draft Before Approval <span className="text-slate-500">(original draft remains preserved above)</span>
                    </label>
                    <textarea
                      rows={3}
                      value={draftResponse}
                      onChange={(e) => setDraftResponse(e.target.value)}
                      className="w-full rounded-lg border border-slate-700/80 bg-navy-950 p-3 text-xs text-white focus:border-violet-400 focus:outline-none"
                    />
                  </div>

                  <div className="grid gap-3 sm:grid-cols-2">
                    <input
                      type="text"
                      value={decisionReason}
                      onChange={(e) => setDecisionReason(e.target.value)}
                      placeholder="Decision rationale / rejection reason (optional)"
                      className="rounded-lg border border-slate-700/80 bg-navy-950 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-violet-400 focus:outline-none"
                    />
                    <input
                      type="text"
                      value={resolutionNote}
                      onChange={(e) => setResolutionNote(e.target.value)}
                      placeholder="Resolution verification note (for Approve & Resolve)"
                      className="rounded-lg border border-slate-700/80 bg-navy-950 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-blue-400 focus:outline-none"
                    />
                  </div>

                  <label className="flex items-center gap-2 rounded-lg border border-slate-800 bg-navy-950/70 px-3 py-2 text-xs text-slate-300">
                    <input
                      type="checkbox"
                      checked={resolutionConfirmed}
                      onChange={(e) => setResolutionConfirmed(e.target.checked)}
                      className="rounded border-slate-600 bg-navy-900 text-blue-500 focus:ring-0"
                    />
                    <span>
                      <strong>Resolution Confirmation:</strong> I confirm the underlying issue has been genuinely verified as resolved.
                    </span>
                  </label>

                  <div className="flex flex-wrap items-center gap-2.5 pt-1">
                    <button
                      type="button"
                      disabled={actionLoading}
                      onClick={() => handleApprove(false)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Approve & Send
                    </button>
                    <button
                      type="button"
                      disabled={actionLoading || !resolutionConfirmed}
                      onClick={() => handleApprove(true)}
                      title={!resolutionConfirmed ? 'Check Resolution Confirmation above first' : undefined}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-500 disabled:cursor-not-allowed disabled:opacity-45"
                    >
                      <ShieldCheck className="h-3.5 w-3.5" />
                      Approve & Resolve
                    </button>
                    <button
                      type="button"
                      disabled={actionLoading}
                      onClick={handleReject}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3.5 py-2 text-xs font-semibold text-rose-200 hover:bg-rose-500/20 disabled:opacity-50"
                    >
                      <XCircle className="h-3.5 w-3.5" />
                      Reject Draft
                    </button>
                  </div>
                </section>

                {/* SECTION 5: External Execution Status */}
                <section className="rounded-2xl border border-slate-800 bg-navy-900/95 p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300">
                      <Cpu className="h-3.5 w-3.5 text-blue-400" />
                      5. External Execution Status
                    </p>
                    <div className="flex flex-wrap items-center gap-2">
                      <ExecutionBadge status={selectedTicket.execution_status} />
                      <MessagingBadge status={selectedTicket.messaging_status} />
                    </div>
                  </div>

                  <div className="grid gap-3 text-xs sm:grid-cols-3">
                    <div className="rounded-lg border border-slate-800 bg-navy-950/75 p-3">
                      <span className="text-slate-400">Configured Automation Provider</span>
                      <p className="mt-1 font-mono text-slate-200">
                        {health?.execution_provider || selectedTicket.execution_provider || 'none'} (
                        {uipathStatus?.connected
                          ? `UiPath Connected: ${uipathStatus.folder_name || uipathStatus.tenant_name}`
                          : 'UiPath Not Connected'})
                      </p>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-navy-950/75 p-3">
                      <span className="text-slate-400">External Job ID</span>
                      <p className="mt-1 font-mono text-slate-200">
                        {selectedTicket.external_job_id || 'None'}
                      </p>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-navy-950/75 p-3">
                      <span className="text-slate-400">Configured Messaging Integration</span>
                      <p className="mt-1 font-mono text-slate-200">
                        {health?.messaging_provider || 'none'}
                      </p>
                    </div>
                  </div>

                  {selectedTicket.execution_result && (
                    <div className="flex items-start gap-2 rounded-lg border border-slate-800 bg-navy-950/90 px-3 py-2.5 text-xs text-slate-300">
                      <MailWarning className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                      <span>{selectedTicket.execution_result}</span>
                    </div>
                  )}

                  {/* Live UiPath Process Selector */}
                  {(() => {
                    const liveReleases = uipathStatus?.releases || [];
                    const selectedRel = liveReleases.find((r) => r.key === selectedReleaseKey) || null;
                    const isApproved = selectedTicket.approval_status === 'APPROVED';
                    const isActiveOrDone =
                      selectedTicket.execution_status === 'QUEUED' ||
                      selectedTicket.execution_status === 'RUNNING' ||
                      selectedTicket.execution_status === 'SUCCEEDED';
                    const isRetryState =
                      selectedTicket.execution_status === 'FAILED' ||
                      selectedTicket.execution_status === 'CANCELLED';
                    const isOrderLookup = selectedTicket.category === 'ORDER_STATUS';
                    const missingOrderRef = isOrderLookup && !selectedTicket.order_reference?.trim();
                    const requiresReleaseSelection =
                      (health?.execution_provider || selectedTicket.execution_provider) === 'uipath';
                    const dispatchDisabled =
                      actionLoading ||
                      !isApproved ||
                      isActiveOrDone ||
                      missingOrderRef ||
                      (requiresReleaseSelection && !selectedReleaseKey);
                    const latestOutputJob =
                      selectedTicket.execution_jobs?.find(
                        (job) => job.output_arguments && Object.keys(job.output_arguments).length > 0,
                      ) || null;
                    const latestOrderLookup =
                      selectedTicket.latest_order_lookup ||
                      selectedTicket.execution_jobs?.find((job) => job.order_lookup_result !== null)
                        ?.order_lookup_result ||
                      null;

                    return (
                      <div className="space-y-3">
                        <div className="rounded-xl border border-slate-800 bg-navy-950/75 p-3 space-y-2 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <label className="font-medium text-slate-300">
                              Target UiPath Process ({uipathStatus?.folder_name || 'Shared'})
                            </label>
                            <button
                              type="button"
                              onClick={checkUiPathHealth}
                              disabled={checkingUiPath}
                              className="inline-flex items-center gap-1 text-[11px] text-blue-400 hover:text-blue-300 disabled:opacity-50"
                            >
                              <RefreshCw className={`h-3 w-3 ${checkingUiPath ? 'animate-spin' : ''}`} />
                              Refresh Processes
                            </button>
                          </div>
                          <p className="text-[11px] text-slate-400">
                            Route:{' '}
                            <span className="font-mono text-sky-300">
                              {isOrderLookup
                                ? 'AgentFlow_OrderStatusLookup.process.RPA.Workflow'
                                : 'AgentFlow_TicketProcessor'}
                            </span>
                          </p>

                          {liveReleases.length === 0 ? (
                            <p className="text-[11px] text-slate-400">
                              No deployed processes available in{' '}
                              <span className="font-mono text-slate-200">
                                {uipathStatus?.folder_name || 'the configured folder'}
                              </span>
                              . Deploy a process in UiPath Orchestrator before dispatching a job.
                            </p>
                          ) : (
                            <>
                              <select
                                value={selectedReleaseKey}
                                onChange={(e) => setSelectedReleaseKey(e.target.value)}
                                disabled={actionLoading || isActiveOrDone}
                                className="w-full rounded-lg border border-slate-700 bg-navy-900 px-3 py-2 text-xs text-white focus:border-blue-500 focus:outline-none disabled:opacity-60"
                              >
                                <option value="">Select a deployed UiPath process...</option>
                                {liveReleases.map((rel) => (
                                  <option key={rel.key} value={rel.key}>
                                    {rel.name} (v{rel.process_version || '?'})
                                  </option>
                                ))}
                              </select>
                              {selectedRel && (
                                <div className="rounded border border-slate-800/80 bg-navy-900/70 px-2.5 py-2 text-[11px] text-slate-300 space-y-0.5">
                                  <p>
                                    Process: <span className="font-medium text-white">{selectedRel.name}</span> •
                                    Version <span className="font-mono">{selectedRel.process_version || '?'}</span>
                                  </p>
                                  <p className="font-mono text-[10px] text-slate-400">
                                    ReleaseKey: {selectedRel.key}
                                  </p>
                                  {selectedRel.description && (
                                    <p className="text-slate-400">{selectedRel.description}</p>
                                  )}
                                </div>
                              )}
                            </>
                          )}
                        </div>

                        {missingOrderRef && !isActiveOrDone && (
                          <div className="flex items-start gap-2 rounded-lg border border-amber-500/35 bg-amber-950/25 px-3 py-2.5 text-xs text-amber-200">
                            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                            <span>
                              Order reference is missing on this ticket. Order Status Lookup requires an order
                              reference (e.g. <span className="font-mono">ORD-88109</span>) before dispatching UiPath.
                            </span>
                          </div>
                        )}

                        {latestOrderLookup && (
                          <div
                            className={`rounded-xl border p-4 text-xs space-y-3 ${
                              latestOrderLookup.lookup_status === 'FOUND'
                                ? 'border-emerald-500/35 bg-gradient-to-br from-emerald-950/25 via-navy-950/80 to-sky-950/20'
                                : latestOrderLookup.lookup_status === 'MALFORMED'
                                  ? 'border-rose-500/40 bg-rose-950/25'
                                  : 'border-amber-500/40 bg-amber-950/20'
                            }`}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex items-center gap-2">
                                {latestOrderLookup.lookup_status === 'FOUND' ? (
                                  <PackageCheck className="h-4 w-4 text-emerald-300" />
                                ) : latestOrderLookup.lookup_status === 'MALFORMED' ? (
                                  <AlertTriangle className="h-4 w-4 text-rose-300" />
                                ) : (
                                  <PackageX className="h-4 w-4 text-amber-300" />
                                )}
                                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-200">
                                  Order Status Lookup Result
                                </p>
                              </div>
                              <span
                                className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 font-mono text-[10px] font-semibold ${
                                  latestOrderLookup.lookup_status === 'FOUND'
                                    ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                                    : latestOrderLookup.lookup_status === 'MALFORMED'
                                      ? 'border-rose-500/40 bg-rose-500/15 text-rose-300'
                                      : 'border-amber-500/40 bg-amber-500/15 text-amber-200'
                                }`}
                              >
                                {formatLookupStatusLabel(latestOrderLookup.lookup_status)}
                              </span>
                            </div>

                            <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                              <div className="rounded-lg border border-slate-800/90 bg-navy-950/85 px-3 py-2.5">
                                <p className="text-[10px] uppercase tracking-wider text-slate-400">Reference ID</p>
                                <p className="mt-1 font-mono text-xs font-semibold text-white">
                                  {latestOrderLookup.reference_id || selectedTicket.order_reference || '—'}
                                </p>
                              </div>
                              <div className="rounded-lg border border-slate-800/90 bg-navy-950/85 px-3 py-2.5">
                                <p className="text-[10px] uppercase tracking-wider text-slate-400">Order Status</p>
                                <p
                                  className={`mt-1 inline-flex rounded px-1.5 py-0.5 text-xs font-semibold ${
                                    latestOrderLookup.lookup_status === 'FOUND'
                                      ? 'bg-emerald-500/15 text-emerald-200'
                                      : latestOrderLookup.lookup_status === 'MALFORMED'
                                        ? 'bg-rose-500/15 text-rose-200'
                                        : 'bg-amber-500/15 text-amber-200'
                                  }`}
                                >
                                  {latestOrderLookup.order_status || 'Unavailable'}
                                </p>
                              </div>
                              <div className="rounded-lg border border-slate-800/90 bg-navy-950/85 px-3 py-2.5">
                                <p className="text-[10px] uppercase tracking-wider text-slate-400">Tracking Number</p>
                                <div className="mt-1 flex items-center justify-between gap-2">
                                  <p className="truncate font-mono text-xs text-slate-100">
                                    {latestOrderLookup.tracking_number || 'Unavailable'}
                                  </p>
                                  {latestOrderLookup.tracking_number && (
                                    <button
                                      type="button"
                                      onClick={() => handleCopyTracking(latestOrderLookup.tracking_number!)}
                                      title="Copy tracking number"
                                      className="inline-flex shrink-0 items-center gap-1 rounded border border-slate-700 bg-navy-900 px-1.5 py-0.5 text-[10px] text-slate-300 hover:bg-slate-800"
                                    >
                                      {copiedTracking ? (
                                        <>
                                          <Check className="h-2.5 w-2.5 text-emerald-300" />
                                          Copied
                                        </>
                                      ) : (
                                        <>
                                          <Copy className="h-2.5 w-2.5" />
                                          Copy
                                        </>
                                      )}
                                    </button>
                                  )}
                                </div>
                              </div>
                              <div className="rounded-lg border border-slate-800/90 bg-navy-950/85 px-3 py-2.5">
                                <p className="text-[10px] uppercase tracking-wider text-slate-400">Estimated Delivery</p>
                                <p className="mt-1 font-mono text-xs text-slate-100">
                                  {latestOrderLookup.estimated_delivery || 'Unavailable'}
                                </p>
                              </div>
                            </div>

                            {latestOrderLookup.summary && (
                              <div className="rounded-lg border border-slate-800/80 bg-navy-950/65 px-3 py-2 text-slate-200 leading-relaxed">
                                {latestOrderLookup.summary}
                              </div>
                            )}
                            {latestOrderLookup.error_message && (
                              <div className="rounded-lg border border-rose-500/35 bg-rose-950/35 px-3 py-2 text-rose-200 font-medium">
                                {latestOrderLookup.error_message}
                              </div>
                            )}
                          </div>
                        )}

                        {latestOutputJob?.output_arguments && Object.keys(latestOutputJob.output_arguments).length > 0 && (
                          <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/15 p-3.5 text-xs space-y-2.5">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-300">
                                Latest Job Output Arguments
                              </p>
                              <span className="font-mono text-[10px] text-emerald-200/80">
                                Attempt #{latestOutputJob.attempt_number}
                                {latestOutputJob.external_job_id ? ` • Job #${latestOutputJob.external_job_id}` : ''}
                              </span>
                            </div>
                            <div className="grid gap-2 sm:grid-cols-2">
                              {Object.entries(latestOutputJob.output_arguments).map(([key, value]) => (
                                <div
                                  key={key}
                                  className="rounded-lg border border-emerald-500/20 bg-navy-950/75 px-2.5 py-2"
                                >
                                  <p className="font-mono text-[10px] text-emerald-300/85">{key}</p>
                                  <p className="mt-0.5 break-words text-xs font-medium text-slate-100">
                                    {formatOutputValue(value)}
                                  </p>
                                </div>
                              ))}
                            </div>
                            <pre className="overflow-x-auto rounded-lg border border-slate-800/80 bg-navy-950/90 p-2.5 font-mono text-[11px] text-slate-200">
                              {JSON.stringify(latestOutputJob.output_arguments, null, 2)}
                            </pre>
                          </div>
                        )}

                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            disabled={dispatchDisabled}
                            onClick={() => handleDispatchExecution(isRetryState)}
                            title={
                              !isApproved
                                ? 'Human approval is required before execution'
                                : isActiveOrDone
                                  ? `Blocked while execution is ${selectedTicket.execution_status}`
                                  : missingOrderRef
                                    ? 'Order reference is required for order status lookup'
                                    : requiresReleaseSelection && !selectedReleaseKey
                                      ? 'Select a deployed UiPath process first'
                                      : undefined
                            }
                            className="inline-flex items-center gap-1.5 rounded-lg border border-blue-500/40 bg-blue-500/10 px-3 py-1.5 text-xs font-medium text-blue-200 hover:bg-blue-500/20 disabled:cursor-not-allowed disabled:opacity-45"
                          >
                            <Play className="h-3.5 w-3.5" />
                            {isOrderLookup
                              ? isRetryState
                                ? 'Retry Order Status Lookup'
                                : 'Dispatch Order Status Lookup'
                              : isRetryState
                                ? 'Retry External Execution'
                                : 'Dispatch External Execution'}
                          </button>
                          <button
                            type="button"
                            disabled={actionLoading}
                            onClick={handleCancelExecution}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-navy-950 px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-800 disabled:opacity-50"
                          >
                            Cancel Execution
                          </button>
                          {selectedTicket.external_job_id && (
                            <button
                              type="button"
                              disabled={actionLoading}
                              onClick={handleSyncExecution}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-navy-950 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50"
                            >
                              <RefreshCw className="h-3.5 w-3.5" />
                              Sync UiPath Job Status
                            </button>
                          )}
                        </div>

                        {selectedTicket.execution_jobs && selectedTicket.execution_jobs.length > 0 && (
                          <div className="space-y-2.5 pt-1">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                                Execution History ({selectedTicket.execution_jobs.length})
                              </p>
                              <span className="text-[11px] text-slate-500">Newest snapshot first</span>
                            </div>
                            <div className="max-h-80 space-y-2.5 overflow-y-auto pr-1">
                              {selectedTicket.execution_jobs.map((job, idx) => {
                                const duration = formatExecutionDuration(job.started_at, job.completed_at);
                                return (
                                  <div
                                    key={job.id}
                                    className={`rounded-xl border p-3.5 text-[11px] space-y-2 ${executionHistoryCardClass(job.status)}`}
                                  >
                                    <div className="flex flex-wrap items-center justify-between gap-2">
                                      <div className="flex flex-wrap items-center gap-2">
                                        <span className="font-mono font-semibold text-slate-100">
                                          Attempt #{job.attempt_number}
                                        </span>
                                        <ExecutionBadge status={job.status} />
                                        {idx === 0 && (
                                          <span className="rounded bg-blue-500/20 px-1.5 py-0.5 font-mono text-[10px] font-medium text-blue-200">
                                            Latest
                                          </span>
                                        )}
                                        {job.external_job_id ? (
                                          <span className="rounded bg-navy-950/80 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                                            Job #{job.external_job_id}
                                          </span>
                                        ) : (
                                          <span className="font-mono text-[10px] text-slate-400">
                                            Pre-dispatch record
                                          </span>
                                        )}
                                      </div>
                                      <span className="text-slate-400">{formatDateTime(job.created_at)}</span>
                                    </div>
                                    <p className="text-[11px] text-slate-300/90">
                                      {executionStateHint(job.status)}
                                    </p>
                                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-slate-300">
                                      <span className="font-medium text-slate-200">
                                        {job.process_name || job.action}
                                      </span>
                                      <span className="text-slate-500">•</span>
                                      <span>by {job.admin_email}</span>
                                      {duration && (
                                        <>
                                          <span className="text-slate-500">•</span>
                                          <span className="font-mono text-emerald-300">Duration: {duration}</span>
                                        </>
                                      )}
                                    </div>
                                    {(job.started_at || job.completed_at) && (
                                      <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-[10px] text-slate-400">
                                        {job.started_at && <span>Started: {formatDateTime(job.started_at)}</span>}
                                        {job.completed_at && <span>Completed: {formatDateTime(job.completed_at)}</span>}
                                      </div>
                                    )}
                                    {job.output_arguments && Object.keys(job.output_arguments).length > 0 && (
                                      <pre className="overflow-x-auto rounded border border-emerald-500/20 bg-navy-950/85 p-2.5 font-mono text-[10px] text-emerald-100">
                                        {JSON.stringify(job.output_arguments, null, 2)}
                                      </pre>
                                    )}
                                    {job.error_details && (
                                      <div
                                        className={`rounded border px-2.5 py-2 ${
                                          job.status === 'CANCELLED'
                                            ? 'border-slate-600/70 bg-slate-900/70 text-slate-300'
                                            : 'border-rose-500/35 bg-rose-950/35 text-rose-200'
                                        }`}
                                      >
                                        <span className="font-semibold">
                                          {job.status === 'CANCELLED' ? 'Cancellation Note: ' : 'Failure Details: '}
                                        </span>
                                        {job.error_details}
                                      </div>
                                    )}
                                  </div>
                                );
                              })}
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </section>

                {/* SECTION 6: Messages and Internal Notes */}
                <section className="rounded-2xl border border-slate-800 bg-navy-900/95 p-5 space-y-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    6. Messages and Internal Notes ({selectedTicket.messages.length})
                  </p>
                  <div className="max-h-60 space-y-2.5 overflow-y-auto pr-1">
                    {selectedTicket.messages.map((m) => (
                      <div
                        key={m.id}
                        className={`rounded-xl border p-3 text-xs ${
                          m.is_internal_note
                            ? 'border-amber-500/35 bg-amber-500/10'
                            : m.is_ai_draft
                              ? 'border-violet-500/35 bg-violet-500/10'
                              : 'border-slate-800 bg-navy-950/75'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-white">
                            {m.sender_name}
                            {m.is_internal_note && (
                              <span className="ml-2 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                                Internal Note
                              </span>
                            )}
                            {m.is_ai_draft && (
                              <span className="ml-2 rounded bg-violet-500/20 px-1.5 py-0.5 text-[10px] text-violet-200">
                                Unapproved AI Draft
                              </span>
                            )}
                          </span>
                          <span className="text-[11px] text-slate-500">{formatDateTime(m.created_at)}</span>
                        </div>
                        <p className="mt-1.5 text-slate-200 whitespace-pre-wrap">{m.content}</p>
                      </div>
                    ))}
                  </div>

                  <form onSubmit={handleAddMessage} className="space-y-2 pt-1">
                    <label className="inline-flex items-center gap-2 text-xs text-slate-400">
                      <input
                        type="checkbox"
                        checked={isInternalNote}
                        onChange={(e) => setIsInternalNote(e.target.checked)}
                        className="rounded border-slate-700 bg-navy-950 text-amber-500 focus:ring-0"
                      />
                      Post as internal staff note (hidden from customer)
                    </label>
                    <div className="flex gap-2">
                      <input
                        type="text"
                        value={replyText}
                        onChange={(e) => setReplyText(e.target.value)}
                        placeholder={
                          isInternalNote ? 'Write internal staff note...' : 'Send manual staff note/reply...'
                        }
                        className="flex-1 rounded-lg border border-slate-700/80 bg-navy-950 px-3.5 py-2 text-xs text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none"
                      />
                      <button
                        type="submit"
                        disabled={actionLoading || !replyText.trim()}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
                      >
                        <Send className="h-3.5 w-3.5" />
                        Post
                      </button>
                    </div>
                  </form>
                </section>

                {/* SECTION 7: Audit History */}
                <section className="rounded-2xl border border-slate-800 bg-navy-900/95 p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      7. Audit History
                    </p>
                    <div className="flex gap-2 text-xs">
                      <button
                        type="button"
                        onClick={() => setAuditTab('approvals')}
                        className={`rounded-md px-2.5 py-1 font-medium ${
                          auditTab === 'approvals'
                            ? 'bg-violet-500/20 text-violet-200 ring-1 ring-violet-500/40'
                            : 'text-slate-400 hover:text-white'
                        }`}
                      >
                        Approval Audits ({selectedTicket.approval_audits.length})
                      </button>
                      <button
                        type="button"
                        onClick={() => setAuditTab('events')}
                        className={`rounded-md px-2.5 py-1 font-medium ${
                          auditTab === 'events'
                            ? 'bg-blue-500/20 text-blue-200 ring-1 ring-blue-500/40'
                            : 'text-slate-400 hover:text-white'
                        }`}
                      >
                        Event Timeline ({selectedTicket.history.length})
                      </button>
                    </div>
                  </div>

                  {auditTab === 'approvals' ? (
                    selectedTicket.approval_audits.length === 0 ? (
                      <p className="text-xs text-slate-400">No approval or rejection decisions recorded yet.</p>
                    ) : (
                      <div className="space-y-3 max-h-80 overflow-y-auto pr-1">
                        {selectedTicket.approval_audits.map((a) => (
                          <div
                            key={a.id}
                            className="rounded-xl border border-slate-800 bg-navy-950/80 p-3.5 text-xs space-y-2"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex flex-wrap items-center gap-2">
                                <span
                                  className={`rounded px-2 py-0.5 font-mono text-[10px] font-semibold ${
                                    a.decision === 'REJECTED'
                                      ? 'bg-rose-500/20 text-rose-300'
                                      : 'bg-emerald-500/20 text-emerald-300'
                                  }`}
                                >
                                  {a.decision}
                                </span>
                                <ExecutionBadge status={a.execution_status} />
                                <MessagingBadge status={a.messaging_status} />
                              </div>
                              <span className="text-[11px] text-slate-500">{formatDateTime(a.created_at)}</span>
                            </div>
                            <p className="text-slate-300">
                              Admin: <span className="font-medium text-white">{a.admin_email}</span>{' '}
                              <span className="font-mono text-[10px] text-slate-500">({a.admin_user_id})</span>
                            </p>
                            {a.decision_reason && (
                              <p className="text-slate-400">Reason: {a.decision_reason}</p>
                            )}
                            <div className="rounded border border-slate-800/80 bg-navy-900/70 p-2">
                              <p className="text-[10px] uppercase tracking-wider text-slate-500">
                                Original AI Draft
                              </p>
                              <p className="mt-1 text-slate-300">{a.original_ai_response}</p>
                            </div>
                            {a.edited_response && (
                              <div className="rounded border border-blue-500/30 bg-blue-950/20 p-2">
                                <p className="text-[10px] uppercase tracking-wider text-blue-300">
                                  Edited Approved Response
                                </p>
                                <p className="mt-1 text-slate-200">{a.edited_response}</p>
                              </div>
                            )}
                            {a.execution_result && (
                              <p className="text-[11px] text-slate-400">
                                Execution Result: {a.execution_result}
                              </p>
                            )}
                          </div>
                        ))}
                      </div>
                    )
                  ) : (
                    <div className="max-h-80 overflow-y-auto pr-1">
                      <TicketTimeline history={selectedTicket.history} />
                    </div>
                  )}
                </section>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
