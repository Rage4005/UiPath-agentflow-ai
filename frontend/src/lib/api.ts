import type {
  AdminMetrics,
  AuthResponse,
  ChatAssistResponse,
  HealthStatus,
  TicketCategory,
  TicketDetail,
  TicketMessage,
  TicketPriority,
  TicketStatus,
  TicketSummary,
  UiPathConnectionStatus,
  UserProfile,
} from '../types';

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api';

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(message: string, status: number, code = 'API_ERROR', details: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string> | undefined),
  };

  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    let code = 'HTTP_ERROR';
    let details: Record<string, unknown> = {};

    try {
      const errBody = await res.json();
      if (errBody?.error) {
        message = errBody.error.message || message;
        code = errBody.error.code || code;
        details = errBody.error.details || {};
      } else if (errBody?.detail) {
        message = typeof errBody.detail === 'string' ? errBody.detail : JSON.stringify(errBody.detail);
      }
    } catch {
      // ignore non-json body
    }

    throw new ApiError(message, res.status, code, details);
  }

  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthStatus>('/health'),

  register: (payload: { email: string; password: string; full_name: string; company: string }) =>
    request<AuthResponse>('/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  login: (payload: { email: string; password: string }) =>
    request<AuthResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  me: (token: string) => request<UserProfile>('/auth/me', {}, token),

  chatAssist: (
    token: string,
    payload: { message: string; order_reference?: string | null; ticket_id?: string | null; auto_create_ticket?: boolean }
  ) =>
    request<ChatAssistResponse>(
      '/chat/assist',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      token
    ),

  createTicket: (
    token: string,
    payload: { subject: string; description: string; order_reference?: string | null; allow_duplicate?: boolean }
  ) =>
    request<TicketDetail>(
      '/tickets',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      token
    ),

  listTickets: (
    token: string,
    filters?: { status?: TicketStatus | ''; priority?: TicketPriority | ''; category?: TicketCategory | ''; search?: string }
  ) => {
    const params = new URLSearchParams();
    if (filters?.status) params.set('status', filters.status);
    if (filters?.priority) params.set('priority', filters.priority);
    if (filters?.category) params.set('category', filters.category);
    if (filters?.search) params.set('search', filters.search);
    const qs = params.toString();
    return request<TicketSummary[]>(`/tickets${qs ? `?${qs}` : ''}`, {}, token);
  },

  getTicket: (token: string, ticketId: string) => request<TicketDetail>(`/tickets/${ticketId}`, {}, token),

  addMessage: (token: string, ticketId: string, content: string, isInternalNote = false) =>
    request<TicketMessage>(
      `/tickets/${ticketId}/messages`,
      {
        method: 'POST',
        body: JSON.stringify({ content, is_internal_note: isInternalNote }),
      },
      token
    ),

  adminMetrics: (token: string) => request<AdminMetrics>('/admin/metrics', {}, token),

  adminListTickets: (
    token: string,
    filters?: { status?: TicketStatus | ''; priority?: TicketPriority | ''; category?: TicketCategory | ''; search?: string }
  ) => {
    const params = new URLSearchParams();
    if (filters?.status) params.set('status', filters.status);
    if (filters?.priority) params.set('priority', filters.priority);
    if (filters?.category) params.set('category', filters.category);
    if (filters?.search) params.set('search', filters.search);
    const qs = params.toString();
    return request<TicketSummary[]>(`/admin/tickets${qs ? `?${qs}` : ''}`, {}, token);
  },

  adminUpdateTicket: (
    token: string,
    ticketId: string,
    payload: {
      status?: TicketStatus;
      priority?: TicketPriority;
      category?: TicketCategory;
      order_reference?: string;
      resolution_confirmed?: boolean;
      resolution_note?: string;
    }
  ) =>
    request<TicketDetail>(
      `/admin/tickets/${ticketId}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      },
      token
    ),

  adminApproveTicket: (
    token: string,
    ticketId: string,
    payload: {
      response_text?: string;
      reason?: string;
      resolve_ticket?: boolean;
      resolution_confirmed?: boolean;
      resolution_note?: string;
    }
  ) =>
    request<TicketDetail>(
      `/admin/tickets/${ticketId}/approve`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      token
    ),

  adminRejectTicket: (
    token: string,
    ticketId: string,
    payload: { reason?: string }
  ) =>
    request<TicketDetail>(
      `/admin/tickets/${ticketId}/reject`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      token
    ),

  adminExecuteTicket: (
    token: string,
    ticketId: string,
    payload: { action?: string; release_key?: string; allow_retry?: boolean; notes?: string } = {}
  ) =>
    request<TicketDetail>(
      `/admin/tickets/${ticketId}/execute`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      token
    ),

  adminCancelExecution: (token: string, ticketId: string) =>
    request<TicketDetail>(
      `/admin/tickets/${ticketId}/execution/cancel`,
      {
        method: 'POST',
      },
      token
    ),

  adminSyncExecution: (token: string, ticketId: string) =>
    request<TicketDetail>(
      `/admin/tickets/${ticketId}/execution/sync`,
      {
        method: 'POST',
      },
      token
    ),

  adminUiPathHealth: (token: string) =>
    request<UiPathConnectionStatus>('/admin/integrations/uipath/health', {}, token),
};
