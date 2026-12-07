import React from 'react';
import { Bot, CheckCircle2, Clock, ShieldAlert, User } from 'lucide-react';
import { formatDateTime } from '../../lib/format';
import type { TicketHistoryItem } from '../../types';

export const TicketTimeline: React.FC<{ history: TicketHistoryItem[] }> = ({ history }) => {
  if (history.length === 0) {
    return <p className="text-sm text-slate-400">No audit events recorded yet.</p>;
  }

  const getIcon = (eventType: string, actorRole: string) => {
    if (eventType === 'APPROVED') return <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />;
    if (eventType === 'APPROVAL_REQUESTED') return <ShieldAlert className="h-3.5 w-3.5 text-violet-400" />;
    if (actorRole === 'ai') return <Bot className="h-3.5 w-3.5 text-blue-400" />;
    if (actorRole === 'system') return <Clock className="h-3.5 w-3.5 text-slate-400" />;
    return <User className="h-3.5 w-3.5 text-slate-300" />;
  };

  return (
    <ol className="space-y-3">
      {history.map((item) => (
        <li
          key={item.id}
          className="relative flex gap-3 rounded-lg border border-slate-800/80 bg-navy-950/60 p-3 text-xs"
        >
          <div className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-slate-700 bg-navy-900">
            {getIcon(item.event_type, item.actor_role)}
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-mono text-[11px] font-semibold text-slate-200">
                {item.event_type.replace(/_/g, ' ')}
              </span>
              <span className="text-[11px] text-slate-500">{formatDateTime(item.created_at)}</span>
            </div>
            <p className="mt-1 text-slate-300">
              <span className="font-medium text-white">{item.actor_name}</span>
              {item.previous_value && item.new_value ? (
                <>
                  {' '}
                  changed from <code className="text-slate-400">{item.previous_value}</code> to{' '}
                  <code className="text-blue-300">{item.new_value}</code>
                </>
              ) : item.new_value ? (
                <>
                  {' '}
                  — <span className="text-slate-300">{item.new_value}</span>
                </>
              ) : null}
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
};
