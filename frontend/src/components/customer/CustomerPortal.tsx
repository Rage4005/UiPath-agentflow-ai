import React, { useCallback, useEffect, useState } from 'react';
import {
  Bot,
  CheckCircle2,
  Clock,
  MessageSquare,
  Plus,
  RefreshCw,
  Search,
  Send,
  ShieldAlert,
  User,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { api } from '../../lib/api';
import { formatDateTime, formatRelativeTime } from '../../lib/format';
import type { TicketDetail, TicketStatus, TicketSummary } from '../../types';
import { ApprovalBadge, CategoryBadge, EscalatedBadge, PriorityBadge, StatusBadge } from '../ui/Badges';
import { TicketTimeline } from '../ui/TicketTimeline';
import { CreateTicketModal } from './CreateTicketModal';
import { SupportChat } from './SupportChat';

interface CustomerPortalProps {
  activeTab: 'chat' | 'tickets';
  onTabChange: (tab: 'chat' | 'tickets') => void;
}

const STEPPER_STAGES: { key: TicketStatus; label: string }[] = [
  { key: 'OPEN', label: 'Logged' },
  { key: 'PENDING_APPROVAL', label: 'Specialist Review' },
  { key: 'IN_PROGRESS', label: 'In Progress' },
  { key: 'RESOLVED', label: 'Resolved' },
];

export const CustomerPortal: React.FC<CustomerPortalProps> = ({ activeTab, onTabChange }) => {
  const { token, user } = useAuth();
  const [tickets, setTickets] = useState<TicketSummary[]>([]);
  const [selectedTicket, setSelectedTicket] = useState<TicketDetail | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<TicketStatus | ''>('');
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [replyText, setReplyText] = useState('');
  const [sendingReply, setSendingReply] = useState(false);
  const [detailTab, setDetailTab] = useState<'thread' | 'history'>('thread');

  const fetchTickets = useCallback(async () => {
    if (!token) return;
    setLoadingList(true);
    try {
      const data = await api.listTickets(token, { status: statusFilter, search });
      setTickets(data);
    } finally {
      setLoadingList(false);
    }
  }, [token, statusFilter, search]);

  useEffect(() => {
    fetchTickets();
  }, [fetchTickets]);

  const openTicketDetail = async (ticketId: string) => {
    if (!token) return;
    const detail = await api.getTicket(token, ticketId);
    setSelectedTicket(detail);
    onTabChange('tickets');
  };

  const handleSendReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !selectedTicket || !replyText.trim()) return;
    setSendingReply(true);
    try {
      await api.addMessage(token, selectedTicket.id, replyText.trim());
      setReplyText('');
      const updated = await api.getTicket(token, selectedTicket.id);
      setSelectedTicket(updated);
      fetchTickets();
    } finally {
      setSendingReply(false);
    }
  };

  if (!token || !user) return null;

  return (
    <div className="space-y-6">
      {/* Top Action Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">
            {activeTab === 'chat' ? 'Customer Support Chat' : 'Ticket History & Tracking'}
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            {activeTab === 'chat'
              ? 'Chat with AgentFlow AI for instant triage and tracked case creation.'
              : 'Monitor real-time ticket status, specialist approvals, and full conversation history.'}
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <button
            onClick={fetchTickets}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-navy-900 px-3 py-2 text-xs font-medium text-slate-300 hover:bg-navy-800"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
          <button
            onClick={() => setShowCreateModal(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-blue-600 to-violet-600 px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-blue-600/20 hover:from-blue-500 hover:to-violet-500"
          >
            <Plus className="h-4 w-4" />
            New Ticket
          </button>
        </div>
      </div>

      {activeTab === 'chat' ? (
        <SupportChat
          token={token}
          userName={user.full_name}
          onOpenTicket={openTicketDetail}
          onTicketCreated={fetchTickets}
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          {/* Ticket List Column */}
          <div className="space-y-4 lg:col-span-5">
            <div className="flex flex-col gap-2.5 sm:flex-row">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search ID or subject..."
                  className="w-full rounded-lg border border-slate-800 bg-navy-900 py-2 pl-9 pr-3 text-xs text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none"
                />
              </div>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value as TicketStatus | '')}
                className="rounded-lg border border-slate-800 bg-navy-900 px-3 py-2 text-xs text-slate-200 focus:border-blue-500 focus:outline-none"
              >
                <option value="">All Statuses</option>
                <option value="OPEN">Open</option>
                <option value="PENDING_APPROVAL">Pending Approval</option>
                <option value="IN_PROGRESS">In Progress</option>
                <option value="RESOLVED">Resolved</option>
              </select>
            </div>

            <div className="space-y-2.5">
              {loadingList ? (
                <div className="rounded-xl border border-slate-800 bg-navy-900/70 p-6 text-center text-xs text-slate-400">
                  Loading tickets...
                </div>
              ) : tickets.length === 0 ? (
                <div className="rounded-xl border border-dashed border-slate-800 bg-navy-900/50 p-8 text-center">
                  <p className="text-sm font-medium text-slate-300">No tickets found</p>
                  <p className="mt-1 text-xs text-slate-500">
                    Start a support chat or click New Ticket to create your first case.
                  </p>
                </div>
              ) : (
                tickets.map((t) => {
                  const selected = selectedTicket?.id === t.id;
                  return (
                    <button
                      key={t.id}
                      onClick={() => openTicketDetail(t.id)}
                      className={`w-full rounded-xl border p-4 text-left transition ${
                        selected
                          ? 'border-blue-500/60 bg-navy-850 ring-1 ring-blue-500/30'
                          : 'border-slate-800/90 bg-navy-900/80 hover:border-slate-700'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-xs font-semibold text-blue-300">
                          {t.ticket_number}
                        </span>
                        <span className="text-[11px] text-slate-500">
                          {formatRelativeTime(t.updated_at)}
                        </span>
                      </div>
                      <p className="mt-1.5 line-clamp-1 text-sm font-medium text-white">{t.subject}</p>
                      <div className="mt-3 flex flex-wrap items-center gap-1.5">
                        <StatusBadge status={t.status} />
                        <PriorityBadge priority={t.priority} />
                        <CategoryBadge category={t.category} />
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          </div>

          {/* Ticket Detail Column */}
          <div className="lg:col-span-7">
            {!selectedTicket ? (
              <div className="flex h-full min-h-[420px] flex-col items-center justify-center rounded-2xl border border-dashed border-slate-800 bg-navy-900/40 p-10 text-center">
                <MessageSquare className="h-10 w-10 text-slate-600" />
                <p className="mt-3 text-sm font-medium text-slate-300">Select a ticket to inspect</p>
                <p className="mt-1 max-w-sm text-xs text-slate-500">
                  View status progression, approved responses, and complete chronological history.
                </p>
              </div>
            ) : (
              <div className="rounded-2xl border border-slate-800 bg-navy-900/90 p-6 shadow-xl">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-blue-300">
                        {selectedTicket.ticket_number}
                      </span>
                      <StatusBadge status={selectedTicket.status} />
                      <PriorityBadge priority={selectedTicket.priority} />
                      <EscalatedBadge escalated={selectedTicket.escalated} />
                      <ApprovalBadge approvalStatus={selectedTicket.approval_status} />
                    </div>
                    <h2 className="mt-2 text-lg font-semibold text-white">{selectedTicket.subject}</h2>
                    <p className="mt-1 text-xs text-slate-400">
                      Created {formatDateTime(selectedTicket.created_at)}
                      {selectedTicket.order_reference && (
                        <>
                          {' '}
                          • Order Ref: <code className="text-slate-200">{selectedTicket.order_reference}</code>
                        </>
                      )}
                    </p>
                  </div>
                </div>

                {/* Status Stepper */}
                <div className="my-4 grid grid-cols-4 gap-2 rounded-xl border border-slate-800/80 bg-navy-950/70 p-3">
                  {STEPPER_STAGES.map((stage) => {
                    const order = ['OPEN', 'PENDING_APPROVAL', 'IN_PROGRESS', 'RESOLVED', 'CLOSED'];
                    const currentIdx = order.indexOf(selectedTicket.status);
                    const stageIdx = order.indexOf(stage.key);
                    const active = currentIdx >= stageIdx;
                    return (
                      <div key={stage.key} className="flex items-center gap-2">
                        {active ? (
                          <CheckCircle2 className="h-4 w-4 shrink-0 text-blue-400" />
                        ) : (
                          <Clock className="h-4 w-4 shrink-0 text-slate-600" />
                        )}
                        <span className={`text-[11px] font-medium ${active ? 'text-slate-200' : 'text-slate-500'}`}>
                          {stage.label}
                        </span>
                      </div>
                    );
                  })}
                </div>

                {selectedTicket.approval_status === 'PENDING' && (
                  <div className="mb-4 flex items-start gap-2.5 rounded-xl border border-violet-500/35 bg-violet-500/10 p-3.5 text-xs text-violet-200">
                    <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-violet-300" />
                    <div>
                      <p className="font-semibold">Awaiting Specialist Authorization</p>
                      <p className="mt-0.5 text-violet-200/80">
                        This request was flagged under enterprise support policy and is currently queued for
                        human specialist approval before final resolution.
                      </p>
                    </div>
                  </div>
                )}

                {/* Sub-tabs */}
                <div className="mb-4 flex gap-4 border-b border-slate-800 text-xs font-medium">
                  <button
                    onClick={() => setDetailTab('thread')}
                    className={`border-b-2 pb-2.5 transition ${
                      detailTab === 'thread'
                        ? 'border-blue-500 text-white'
                        : 'border-transparent text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    Conversation ({selectedTicket.messages.length})
                  </button>
                  <button
                    onClick={() => setDetailTab('history')}
                    className={`border-b-2 pb-2.5 transition ${
                      detailTab === 'history'
                        ? 'border-blue-500 text-white'
                        : 'border-transparent text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    Audit History ({selectedTicket.history.length})
                  </button>
                </div>

                {detailTab === 'thread' ? (
                  <div className="space-y-4">
                    <div className="max-h-72 space-y-3 overflow-y-auto pr-1">
                      {selectedTicket.messages.map((msg) => (
                        <div
                          key={msg.id}
                          className={`rounded-xl border p-3.5 text-xs ${
                            msg.sender_role === 'customer'
                              ? 'border-blue-500/25 bg-blue-500/10'
                              : 'border-slate-800 bg-navy-950/80'
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="inline-flex items-center gap-1.5 font-semibold text-white">
                              {msg.sender_role === 'ai' ? (
                                <Bot className="h-3.5 w-3.5 text-blue-400" />
                              ) : (
                                <User className="h-3.5 w-3.5 text-slate-300" />
                              )}
                              {msg.sender_name}
                            </span>
                            <span className="text-[11px] text-slate-500">
                              {formatDateTime(msg.created_at)}
                            </span>
                          </div>
                          <p className="mt-2 leading-relaxed text-slate-200 whitespace-pre-wrap">
                            {msg.content}
                          </p>
                        </div>
                      ))}
                    </div>

                    <form onSubmit={handleSendReply} className="flex gap-2 pt-2">
                      <input
                        type="text"
                        value={replyText}
                        onChange={(e) => setReplyText(e.target.value)}
                        placeholder="Add a follow-up message..."
                        className="flex-1 rounded-lg border border-slate-700/80 bg-navy-950 px-3.5 py-2 text-xs text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none"
                      />
                      <button
                        type="submit"
                        disabled={sendingReply || !replyText.trim()}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
                      >
                        <Send className="h-3.5 w-3.5" />
                        Reply
                      </button>
                    </form>
                  </div>
                ) : (
                  <div className="max-h-80 overflow-y-auto pr-1">
                    <TicketTimeline history={selectedTicket.history} />
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {showCreateModal && (
        <CreateTicketModal
          token={token}
          onClose={() => setShowCreateModal(false)}
          onCreated={(created) => {
            setShowCreateModal(false);
            setSelectedTicket(created);
            fetchTickets();
            onTabChange('tickets');
          }}
          onOpenExisting={(existingId) => {
            setShowCreateModal(false);
            openTicketDetail(existingId);
          }}
        />
      )}
    </div>
  );
};
