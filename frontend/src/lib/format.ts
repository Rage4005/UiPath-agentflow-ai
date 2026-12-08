import type {
  ApprovalStatus,
  ExecutionStatus,
  MessagingDeliveryStatus,
  TicketCategory,
  TicketPriority,
  TicketStatus,
} from '../types';

export function formatCategory(category: TicketCategory): string {
  const labels: Record<TicketCategory, string> = {
    ORDER_STATUS: 'Order Status',
    REFUND_REQUEST: 'Refund Request',
    PRODUCT_QUESTION: 'Product Question',
    TECHNICAL_ISSUE: 'Technical Issue',
    GENERAL_ENQUIRY: 'General Enquiry',
  };
  return labels[category] || category;
}

export function formatStatus(status: TicketStatus): string {
  const labels: Record<TicketStatus, string> = {
    OPEN: 'Open',
    PENDING_APPROVAL: 'Pending Approval',
    IN_PROGRESS: 'In Progress',
    RESOLVED: 'Resolved',
    CLOSED: 'Closed',
  };
  return labels[status] || status;
}

export function formatApprovalStatus(status: ApprovalStatus): string {
  const labels: Record<ApprovalStatus, string> = {
    NOT_REQUIRED: 'Auto-Triaged',
    PENDING: 'Awaiting Human Approval',
    APPROVED: 'Approved',
    REJECTED: 'Rejected',
  };
  return labels[status] || status;
}

export function formatExecutionStatus(status: ExecutionStatus): string {
  const labels: Record<ExecutionStatus, string> = {
    NOT_REQUESTED: 'Not Requested',
    AWAITING_APPROVAL: 'Awaiting Approval',
    APPROVED: 'Approved (Not Executed)',
    QUEUED: 'Queued',
    RUNNING: 'Running',
    SUCCEEDED: 'Succeeded',
    FAILED: 'Failed',
    CANCELLED: 'Cancelled',
  };
  return labels[status] || status;
}

export function executionStatusColorClass(status: ExecutionStatus): string {
  switch (status) {
    case 'NOT_REQUESTED':
      return 'border-slate-700 bg-slate-800/70 text-slate-300';
    case 'AWAITING_APPROVAL':
      return 'border-violet-500/40 bg-violet-500/15 text-violet-200';
    case 'APPROVED':
      return 'border-blue-500/40 bg-blue-500/15 text-blue-200';
    case 'QUEUED':
      return 'border-sky-500/40 bg-sky-500/15 text-sky-200';
    case 'RUNNING':
      return 'border-amber-500/40 bg-amber-500/15 text-amber-200';
    case 'SUCCEEDED':
      return 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300';
    case 'FAILED':
      return 'border-rose-500/40 bg-rose-500/15 text-rose-300';
    case 'CANCELLED':
      return 'border-slate-600 bg-slate-800/80 text-slate-400';
  }
}

export function formatMessagingStatus(status: MessagingDeliveryStatus): string {
  const labels: Record<MessagingDeliveryStatus, string> = {
    NOT_APPLICABLE: 'Not Sent',
    APPROVED_NOT_SENT: 'Approved — Not Sent (No Messaging Integration)',
    SENT: 'Sent via Messaging Integration',
    FAILED: 'Delivery Failed',
  };
  return labels[status] || status;
}

export function formatRelativeTime(isoString: string): string {
  const date = new Date(isoString);
  const diffMs = Date.now() - date.getTime();
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 7) return `${days}d ago`;
  return date.toLocaleDateString();
}

export function formatDateTime(isoString: string): string {
  return new Date(isoString).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function priorityColorClass(priority: TicketPriority): string {
  switch (priority) {
    case 'HIGH':
      return 'bg-rose-500/15 text-rose-300 border-rose-500/30';
    case 'MEDIUM':
      return 'bg-amber-500/15 text-amber-300 border-amber-500/30';
    case 'LOW':
      return 'bg-sky-500/15 text-sky-300 border-sky-500/30';
  }
}

export function statusColorClass(status: TicketStatus): string {
  switch (status) {
    case 'OPEN':
      return 'bg-blue-500/15 text-blue-300 border-blue-500/30';
    case 'PENDING_APPROVAL':
      return 'bg-violet-500/15 text-violet-300 border-violet-500/30';
    case 'IN_PROGRESS':
      return 'bg-amber-500/15 text-amber-300 border-amber-500/30';
    case 'RESOLVED':
      return 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30';
    case 'CLOSED':
      return 'bg-slate-500/15 text-slate-300 border-slate-500/30';
  }
}

export function executionHistoryCardClass(status: ExecutionStatus): string {
  switch (status) {
    case 'QUEUED':
      return 'border-sky-500/35 border-l-4 border-l-sky-400 bg-sky-950/15';
    case 'RUNNING':
      return 'border-amber-500/40 border-l-4 border-l-amber-400 bg-amber-950/20';
    case 'SUCCEEDED':
      return 'border-emerald-500/35 border-l-4 border-l-emerald-400 bg-emerald-950/15';
    case 'FAILED':
      return 'border-rose-500/40 border-l-4 border-l-rose-400 bg-rose-950/20';
    case 'CANCELLED':
      return 'border-slate-700 border-l-4 border-l-slate-500 bg-slate-900/40';
    default:
      return 'border-slate-800/90 bg-navy-950/75';
  }
}

export function formatExecutionDuration(
  startedAt: string | null | undefined,
  completedAt: string | null | undefined,
): string | null {
  if (!startedAt || !completedAt) return null;
  const startMs = new Date(startedAt).getTime();
  const endMs = new Date(completedAt).getTime();
  if (Number.isNaN(startMs) || Number.isNaN(endMs) || endMs < startMs) return null;
  const diffMs = endMs - startMs;
  if (diffMs < 1000) return `${diffMs}ms`;
  const secs = diffMs / 1000;
  if (secs < 60) return `${secs.toFixed(1)}s`;
  const mins = Math.floor(secs / 60);
  const remSecs = Math.round(secs % 60);
  return `${mins}m ${remSecs}s`;
}

export function formatOutputValue(value: unknown): string {
  if (value === null || value === undefined) return 'null';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return JSON.stringify(value);
}

export function executionStateHint(status: ExecutionStatus): string {
  switch (status) {
    case 'QUEUED':
      return 'Submitted to Orchestrator queue, awaiting Serverless worker';
    case 'RUNNING':
      return 'Actively executing in UiPath Cloud Serverless runtime';
    case 'SUCCEEDED':
      return 'Completed successfully in Orchestrator (ticket resolution remains manual)';
    case 'FAILED':
      return 'Execution failed — review details below before retrying';
    case 'CANCELLED':
      return 'Cancelled before completion';
    case 'APPROVED':
      return 'Approved by human reviewer and ready for dispatch';
    case 'AWAITING_APPROVAL':
      return 'Blocked pending human approval';
    default:
      return 'External automation not requested';
  }
}

export function formatLookupStatusLabel(
  status: 'FOUND' | 'NOT_FOUND' | 'MISSING_REFERENCE' | 'MALFORMED',
): string {
  switch (status) {
    case 'FOUND':
      return 'Order Found';
    case 'NOT_FOUND':
      return 'Order Not Found';
    case 'MISSING_REFERENCE':
      return 'Missing Order Reference';
    case 'MALFORMED':
      return 'Malformed Output';
  }
}
