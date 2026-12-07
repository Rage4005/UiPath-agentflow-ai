export type UserRole = 'customer' | 'agent' | 'admin';

export type TicketCategory =
  | 'ORDER_STATUS'
  | 'REFUND_REQUEST'
  | 'PRODUCT_QUESTION'
  | 'TECHNICAL_ISSUE'
  | 'GENERAL_ENQUIRY';

export type TicketPriority = 'LOW' | 'MEDIUM' | 'HIGH';

export type TicketStatus =
  | 'OPEN'
  | 'PENDING_APPROVAL'
  | 'IN_PROGRESS'
  | 'RESOLVED'
  | 'CLOSED';

export type ApprovalStatus = 'NOT_REQUIRED' | 'PENDING' | 'APPROVED' | 'REJECTED';

export type ExecutionStatus =
  | 'NOT_REQUESTED'
  | 'AWAITING_APPROVAL'
  | 'APPROVED'
  | 'QUEUED'
  | 'RUNNING'
  | 'SUCCEEDED'
  | 'FAILED'
  | 'CANCELLED';

export type MessagingDeliveryStatus =
  | 'NOT_APPLICABLE'
  | 'APPROVED_NOT_SENT'
  | 'SENT'
  | 'FAILED';

export type ApprovalDecisionType = 'APPROVED' | 'EDITED_AND_APPROVED' | 'REJECTED';

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  company: string;
  role: UserRole;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  auth_mode: string;
  user: UserProfile;
}

export interface HealthStatus {
  status: string;
  app: string;
  environment: string;
  storage_mode: 'local' | 'supabase';
  auth_mode: 'local' | 'supabase';
  ai_provider: string;
  messaging_provider?: string;
  execution_provider?: string;
  database_connected: boolean;
  uipath_integration: string;
}

export interface AIAnalysisResult {
  category: TicketCategory;
  priority: TicketPriority;
  confidence: number;
  suggested_response: string;
  requires_human_approval: boolean;
  approval_reason: string | null;
  reasoning: string;
  provider: string;
  model: string;
}

export interface TicketMessage {
  id: string;
  ticket_id: string;
  sender_id: string | null;
  sender_role: string;
  sender_name: string;
  content: string;
  is_internal_note: boolean;
  is_ai_draft: boolean;
  created_at: string;
}

export interface TicketHistoryItem {
  id: string;
  ticket_id: string;
  actor_id: string | null;
  actor_name: string;
  actor_role: string;
  event_type: string;
  previous_value: string | null;
  new_value: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface ApprovalAudit {
  id: string;
  ticket_id: string;
  admin_user_id: string;
  admin_email: string;
  admin_name: string;
  original_ai_response: string;
  edited_response: string | null;
  final_response: string | null;
  decision: ApprovalDecisionType;
  decision_reason: string | null;
  execution_status: ExecutionStatus;
  execution_result: string | null;
  messaging_status: MessagingDeliveryStatus;
  created_at: string;
}

export interface TicketSummary {
  id: string;
  ticket_number: string;
  customer_id: string;
  customer_name: string;
  customer_email: string;
  subject: string;
  description: string;
  order_reference: string | null;
  category: TicketCategory;
  priority: TicketPriority;
  status: TicketStatus;
  approval_status: ApprovalStatus;
  requires_human_approval: boolean;
  approval_reason: string | null;
  execution_status: ExecutionStatus;
  execution_provider: string;
  execution_result: string | null;
  external_job_id: string | null;
  messaging_status: MessagingDeliveryStatus;
  escalated: boolean;
  resolution_confirmed: boolean;
  resolution_note: string | null;
  ai_provider: string;
  ai_confidence: number;
  ai_reasoning: string;
  suggested_response: string;
  approved_response: string | null;
  assigned_to: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export interface OrderLookupResult {
  lookup_status: 'FOUND' | 'NOT_FOUND' | 'MISSING_REFERENCE' | 'MALFORMED';
  reference_id: string | null;
  order_status: string | null;
  tracking_number: string | null;
  estimated_delivery: string | null;
  summary: string | null;
  error_message: string | null;
}

export interface ExecutionJob {
  id: string;
  ticket_id: string;
  attempt_number: number;
  provider: string;
  external_job_id: string | null;
  external_job_key: string | null;
  release_key: string | null;
  process_name: string | null;
  action: string;
  admin_user_id: string;
  admin_email: string;
  admin_name: string;
  status: ExecutionStatus;
  started_at: string | null;
  completed_at: string | null;
  output_arguments: Record<string, unknown> | null;
  order_lookup_result: OrderLookupResult | null;
  error_details: string | null;
  created_at: string;
}

export interface TicketDetail extends TicketSummary {
  messages: TicketMessage[];
  history: TicketHistoryItem[];
  approval_audits: ApprovalAudit[];
  execution_jobs: ExecutionJob[];
  latest_order_lookup: OrderLookupResult | null;
}

export interface ChatAssistResponse {
  reply: string;
  analysis: AIAnalysisResult;
  ticket: TicketSummary | null;
  duplicate_detected: boolean;
  existing_ticket_id: string | null;
  existing_ticket_number: string | null;
}

export interface ActivityItem {
  id: string;
  ticket_id: string;
  ticket_number: string;
  subject: string;
  actor_name: string;
  actor_role: string;
  event_type: string;
  previous_value: string | null;
  new_value: string | null;
  created_at: string;
}

export interface AdminMetrics {
  total_tickets: number;
  open_tickets: number;
  pending_approval_tickets: number;
  in_progress_tickets: number;
  resolved_tickets: number;
  closed_tickets: number;
  high_priority_tickets: number;
  approval_queue_count: number;
  priority_distribution: { priority: TicketPriority; count: number }[];
  category_distribution: { category: TicketCategory; count: number }[];
  recent_activity: ActivityItem[];
}

export interface UiPathRelease {
  id: number | string | null;
  key: string;
  name: string;
  process_key: string | null;
  process_version: string | null;
  description: string | null;
}

export interface UiPathConnectionStatus {
  provider: string;
  configured: boolean;
  connected: boolean;
  token_acquired: boolean;
  token_scope: string;
  organization_name: string;
  tenant_name: string;
  folder_configured: boolean;
  folder_name: string | null;
  missing_fields: string[];
  releases_count: number;
  releases: UiPathRelease[];
  error: string | null;
  last_synced_at: string | null;
  checked_at: string;
}
