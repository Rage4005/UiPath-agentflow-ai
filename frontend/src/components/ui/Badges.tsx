import React from 'react';
import {
  AlertOctagon,
  Ban,
  CheckCircle2,
  Clock,
  Cpu,
  Loader2,
  MailCheck,
  MailWarning,
  ShieldAlert,
  XCircle,
} from 'lucide-react';
import {
  executionStatusColorClass,
  formatApprovalStatus,
  formatCategory,
  formatExecutionStatus,
  formatMessagingStatus,
  formatStatus,
  priorityColorClass,
  statusColorClass,
} from '../../lib/format';
import type {
  ApprovalStatus,
  ExecutionStatus,
  MessagingDeliveryStatus,
  TicketCategory,
  TicketPriority,
  TicketStatus,
} from '../../types';

export const StatusBadge: React.FC<{ status: TicketStatus }> = ({ status }) => (
  <span
    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${statusColorClass(status)}`}
  >
    <span className="h-1.5 w-1.5 rounded-full bg-current" />
    {formatStatus(status)}
  </span>
);

export const PriorityBadge: React.FC<{ priority: TicketPriority }> = ({ priority }) => (
  <span
    className={`inline-flex items-center rounded-md border px-2 py-0.5 font-mono text-[11px] font-semibold tracking-wide ${priorityColorClass(priority)}`}
  >
    {priority}
  </span>
);

export const CategoryBadge: React.FC<{ category: TicketCategory }> = ({ category }) => (
  <span className="inline-flex items-center rounded-md border border-slate-700/80 bg-navy-800/90 px-2 py-0.5 text-xs font-medium text-slate-300">
    {formatCategory(category)}
  </span>
);

export const ApprovalBadge: React.FC<{ approvalStatus: ApprovalStatus }> = ({ approvalStatus }) => {
  if (approvalStatus === 'NOT_REQUIRED') return null;

  const styles: Record<Exclude<ApprovalStatus, 'NOT_REQUIRED'>, string> = {
    PENDING: 'border-violet-500/40 bg-violet-500/15 text-violet-200',
    APPROVED: 'border-emerald-500/35 bg-emerald-500/15 text-emerald-300',
    REJECTED: 'border-rose-500/35 bg-rose-500/15 text-rose-300',
  };

  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium ${styles[approvalStatus]}`}
    >
      <ShieldAlert className="h-3 w-3" />
      {formatApprovalStatus(approvalStatus)}
    </span>
  );
};

const executionStatusIcon = (status: ExecutionStatus): React.ReactNode => {
  switch (status) {
    case 'QUEUED':
      return <Clock className="h-3 w-3" />;
    case 'RUNNING':
      return <Loader2 className="h-3 w-3 animate-spin" />;
    case 'SUCCEEDED':
      return <CheckCircle2 className="h-3 w-3" />;
    case 'FAILED':
      return <XCircle className="h-3 w-3" />;
    case 'CANCELLED':
      return <Ban className="h-3 w-3" />;
    default:
      return <Cpu className="h-3 w-3" />;
  }
};

export const ExecutionBadge: React.FC<{ status: ExecutionStatus }> = ({ status }) => (
  <span
    className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium ${executionStatusColorClass(status)}`}
  >
    {executionStatusIcon(status)}
    {formatExecutionStatus(status)}
  </span>
);

export const EscalatedBadge: React.FC<{ escalated: boolean }> = ({ escalated }) => {
  if (!escalated) return null;
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-rose-500/40 bg-rose-500/15 px-2 py-0.5 text-[11px] font-semibold text-rose-200">
      <AlertOctagon className="h-3 w-3" />
      Escalated
    </span>
  );
};

export const MessagingBadge: React.FC<{ status: MessagingDeliveryStatus }> = ({ status }) => {
  if (status === 'NOT_APPLICABLE') return null;
  const cls =
    status === 'SENT'
      ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
      : status === 'FAILED'
        ? 'border-rose-500/35 bg-rose-500/10 text-rose-300'
        : 'border-amber-500/35 bg-amber-500/10 text-amber-200';
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-medium ${cls}`}>
      {status === 'SENT' ? <MailCheck className="h-3 w-3" /> : <MailWarning className="h-3 w-3" />}
      {formatMessagingStatus(status)}
    </span>
  );
};
