import React, { useState } from 'react';
import { AlertTriangle, Plus, X } from 'lucide-react';
import { ApiError, api } from '../../lib/api';
import type { TicketDetail } from '../../types';

interface CreateTicketModalProps {
  token: string;
  onClose: () => void;
  onCreated: (ticket: TicketDetail) => void;
  onOpenExisting: (ticketId: string) => void;
}

export const CreateTicketModal: React.FC<CreateTicketModalProps> = ({
  token,
  onClose,
  onCreated,
  onOpenExisting,
}) => {
  const [subject, setSubject] = useState('');
  const [orderReference, setOrderReference] = useState('');
  const [description, setDescription] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [duplicateInfo, setDuplicateInfo] = useState<{ id: string; number: string } | null>(null);

  const submitTicket = async (allowDuplicate = false) => {
    setSubmitting(true);
    setError(null);
    try {
      const created = await api.createTicket(token, {
        subject,
        description,
        order_reference: orderReference.trim() || null,
        allow_duplicate: allowDuplicate,
      });
      onCreated(created);
    } catch (err) {
      if (err instanceof ApiError && err.code === 'DUPLICATE_TICKET') {
        setDuplicateInfo({
          id: String(err.details.existing_ticket_id || ''),
          number: String(err.details.existing_ticket_number || ''),
        });
      } else {
        setError(err instanceof Error ? err.message : 'Unable to create ticket.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    submitTicket(false);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-slate-800 bg-navy-900 p-6 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 pb-4">
          <div>
            <h3 className="text-base font-semibold text-white">Create Support Ticket</h3>
            <p className="mt-0.5 text-xs text-slate-400">
              AI triage will automatically categorize, prioritize, and route your request.
            </p>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {duplicateInfo && (
          <div className="mt-4 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-xs text-amber-100">
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
              <div className="space-y-2">
                <p className="font-semibold">
                  Similar active ticket detected: <span className="font-mono">{duplicateInfo.number}</span>
                </p>
                <p className="text-amber-200/80">
                  To avoid duplicate queues, we recommend continuing in your existing ticket. If this is
                  genuinely a separate request, you can still submit it.
                </p>
                <div className="flex flex-wrap gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => onOpenExisting(duplicateInfo.id)}
                    className="rounded-md bg-amber-500 px-3 py-1.5 font-semibold text-navy-950 hover:bg-amber-400"
                  >
                    Open {duplicateInfo.number}
                  </button>
                  <button
                    type="button"
                    onClick={() => submitTicket(true)}
                    disabled={submitting}
                    className="rounded-md border border-amber-500/40 px-3 py-1.5 font-medium text-amber-200 hover:bg-amber-500/20"
                  >
                    Create Separate Ticket Anyway
                  </button>
                </div>
              </div>
            </div>
          </div>
        )}

        {error && (
          <div className="mt-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">Subject</label>
            <input
              type="text"
              required
              minLength={4}
              maxLength={200}
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              placeholder="e.g., Double charge on invoice ORD-88412"
              className="w-full rounded-lg border border-slate-700/80 bg-navy-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Order / Reference ID <span className="text-slate-500">(optional)</span>
            </label>
            <input
              type="text"
              maxLength={64}
              value={orderReference}
              onChange={(e) => setOrderReference(e.target.value)}
              placeholder="ORD-12345"
              className="w-full rounded-lg border border-slate-700/80 bg-navy-950 px-3 py-2 font-mono text-sm text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">Description</label>
            <textarea
              required
              minLength={10}
              maxLength={5000}
              rows={4}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Describe the issue, expected outcome, and any relevant timestamps or error codes..."
              className="w-full rounded-lg border border-slate-700/80 bg-navy-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
          </div>

          <div className="flex items-center justify-end gap-3 border-t border-slate-800 pt-4">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-700 px-4 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-blue-600 to-violet-600 px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-blue-600/20 hover:from-blue-500 hover:to-violet-500 disabled:opacity-60"
            >
              <Plus className="h-3.5 w-3.5" />
              {submitting ? 'Submitting...' : 'Submit Ticket'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
