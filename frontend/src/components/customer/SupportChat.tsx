import React, { useState } from 'react';
import { ArrowUpRight, Bot, Send, ShieldAlert, Sparkles, User } from 'lucide-react';
import { api } from '../../lib/api';
import type { AIAnalysisResult, TicketSummary } from '../../types';
import { CategoryBadge, PriorityBadge, StatusBadge } from '../ui/Badges';

interface ChatTurn {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  analysis?: AIAnalysisResult;
  ticket?: TicketSummary | null;
  duplicate?: boolean;
}

interface SupportChatProps {
  token: string;
  userName: string;
  onOpenTicket: (ticketId: string) => void;
  onTicketCreated: () => void;
}

const STARTER_PROMPTS = [
  'Where is my order ORD-99210? Tracking has not updated in 3 days.',
  'We were double charged $750 on invoice ORD-4401 and need a refund.',
  'Our Okta SSO integration is throwing HTTP 500 timeout errors in production.',
  'Does the Enterprise plan support 7-year audit log retention?',
];

export const SupportChat: React.FC<SupportChatProps> = ({
  token,
  userName,
  onOpenTicket,
  onTicketCreated,
}) => {
  const [turns, setTurns] = useState<ChatTurn[]>([
    {
      id: 'welcome',
      role: 'assistant',
      content: `Hello ${userName.split(' ')[0]}. Describe your request below — AgentFlow AI will classify urgency, check for existing open tickets, and either guide you immediately or route sensitive requests for specialist approval.`,
    },
  ]);
  const [input, setInput] = useState('');
  const [orderRef, setOrderRef] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const sendMessage = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || sending) return;

    const userTurn: ChatTurn = {
      id: `u-${Date.now()}`,
      role: 'user',
      content: trimmed,
    };
    setTurns((prev) => [...prev, userTurn]);
    setInput('');
    setError(null);
    setSending(true);

    try {
      const res = await api.chatAssist(token, {
        message: trimmed,
        order_reference: orderRef.trim() || null,
        auto_create_ticket: true,
      });

      const assistantTurn: ChatTurn = {
        id: `a-${Date.now()}`,
        role: 'assistant',
        content: res.reply,
        analysis: res.analysis,
        ticket: res.ticket,
        duplicate: res.duplicate_detected,
      };
      setTurns((prev) => [...prev, assistantTurn]);
      setOrderRef('');
      if (res.ticket && !res.duplicate_detected) {
        onTicketCreated();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to process support chat.');
    } finally {
      setSending(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    sendMessage(input);
  };

  return (
    <div className="flex h-[calc(100vh-11rem)] min-h-[540px] flex-col rounded-2xl border border-slate-800/90 bg-navy-900/90 shadow-xl shadow-black/30">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 px-6 py-4">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500/25 to-violet-500/25 ring-1 ring-blue-500/30">
            <Sparkles className="h-4 w-4 text-blue-300" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-white">AI Support Concierge</h2>
            <p className="text-xs text-slate-400">
              Automatic triage, duplicate protection, and tracked ticket creation
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {STARTER_PROMPTS.slice(0, 2).map((prompt) => (
            <button
              key={prompt}
              type="button"
              onClick={() => setInput(prompt)}
              className="rounded-md border border-slate-700/80 bg-navy-950 px-2.5 py-1 text-[11px] text-slate-300 transition hover:border-blue-500/40 hover:text-white"
            >
              {prompt.slice(0, 34)}...
            </button>
          ))}
        </div>
      </div>

      {/* Chat Stream */}
      <div className="flex-1 space-y-4 overflow-y-auto p-6">
        {turns.map((turn) => (
          <div
            key={turn.id}
            className={`flex gap-3 ${turn.role === 'user' ? 'justify-end' : 'justify-start'}`}
          >
            {turn.role === 'assistant' && (
              <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-blue-500/30 bg-blue-500/15">
                <Bot className="h-4 w-4 text-blue-300" />
              </div>
            )}

            <div
              className={`max-w-2xl space-y-2.5 rounded-2xl px-4 py-3 text-sm ${
                turn.role === 'user'
                  ? 'bg-gradient-to-r from-blue-600 to-violet-600 text-white shadow-lg shadow-blue-600/15'
                  : 'border border-slate-800 bg-navy-950/90 text-slate-200'
              }`}
            >
              <p className="leading-relaxed whitespace-pre-wrap">{turn.content}</p>

              {turn.analysis && (
                <div className="flex flex-wrap items-center gap-2 border-t border-slate-800/90 pt-2.5">
                  <CategoryBadge category={turn.analysis.category} />
                  <PriorityBadge priority={turn.analysis.priority} />
                  <span className="font-mono text-[11px] text-slate-400">
                    {Math.round(turn.analysis.confidence * 100)}% conf.
                  </span>
                  {turn.analysis.requires_human_approval && (
                    <span className="inline-flex items-center gap-1 rounded-md border border-violet-500/40 bg-violet-500/15 px-2 py-0.5 text-[11px] font-medium text-violet-200">
                      <ShieldAlert className="h-3 w-3" />
                      Human Approval Required
                    </span>
                  )}
                </div>
              )}

              {turn.ticket && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-navy-900/90 px-3 py-2 text-xs">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-semibold text-blue-300">
                      {turn.ticket.ticket_number}
                    </span>
                    <StatusBadge status={turn.ticket.status} />
                    {turn.duplicate && (
                      <span className="text-[11px] text-amber-300">(Existing ticket linked)</span>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => onOpenTicket(turn.ticket!.id)}
                    className="inline-flex items-center gap-1 font-medium text-blue-400 hover:text-blue-300"
                  >
                    View Ticket
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}
            </div>

            {turn.role === 'user' && (
              <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-slate-700 bg-navy-800">
                <User className="h-4 w-4 text-slate-300" />
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Composer */}
      <form onSubmit={handleSubmit} className="border-t border-slate-800/80 bg-navy-950/60 p-4">
        {error && (
          <p className="mb-2 text-xs text-rose-300">{error}</p>
        )}
        <div className="flex flex-col gap-2.5 sm:flex-row">
          <input
            type="text"
            value={orderRef}
            onChange={(e) => setOrderRef(e.target.value)}
            placeholder="Order Ref (optional)"
            className="w-full rounded-lg border border-slate-700/80 bg-navy-900 px-3 py-2.5 font-mono text-xs text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none sm:w-44"
          />
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Describe your order issue, billing question, or technical incident..."
            className="flex-1 rounded-lg border border-slate-700/80 bg-navy-900 px-4 py-2.5 text-sm text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={sending || input.trim().length < 3}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-blue-600 to-violet-600 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-blue-600/20 transition hover:from-blue-500 hover:to-violet-500 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            {sending ? 'Analyzing...' : 'Send'}
          </button>
        </div>
      </form>
    </div>
  );
};
