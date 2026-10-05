// LexLoom Canonical Domain & API Types

// ── Auth ────────────────────────────────────────────────────────────────────

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: UserOut;
}

export interface UserOut {
  id: string;
  email: string;
  username: string | null;
  full_name: string | null;
  role?: string;
  state?: string | null;
  city?: string | null;
  address?: string | null;
}

// ── Notifications ───────────────────────────────────────────────────────────

export interface Notification {
  id: string;
  title: string;
  message: string;
  type: "info" | "success" | "warning";
  is_read: boolean;
  created_at: string;
}

// ── Profile Stats ───────────────────────────────────────────────────────────

export interface ProfileStats {
  active_cases: number;
  generated_notices: number;
  evidence_files: number;
  privacy_standard: string;
}

// ── Cases ───────────────────────────────────────────────────────────────────

export type CaseStatus =
  | "active"
  | "pending"
  | "analyzing"
  | "plan_generated"
  | "resolved"
  | "archived"
  | "closed"
  | "ACTIVE"
  | "DRAFT"
  | "ACTION_REQUIRED"
  | "ESCALATED"
  | "RESOLVED"
  | "ARCHIVED";

export type CasePriority = "low" | "medium" | "high" | "urgent";

export interface Case {
  id: string;
  title?: string;
  description?: string;
  case_number?: string;
  court_name?: string;
  domain?: string;
  issue?: string;
  subcategory?: string;
  urgency?: string;
  priority?: CasePriority | string;
  location?: string;
  status: CaseStatus | string;
  summary?: string;
  relevant_laws?: string;
  created_at: string;
  updated_at?: string;
}

export interface DashboardSummary {
  total_cases: number;
  status_counts: Record<string, number>;
  evidence_uploaded: number;
  documents_generated: number;
  recent_cases: Case[];
}

// ── Evidence & Documents ────────────────────────────────────────────────────

export interface ExtractedEntities {
  dates?: string[];
  amounts?: string[];
  parties?: string[];
}

export interface EvidenceResponse {
  id?: string;
  evidence_id?: string;
  case_id?: string;
  file_name: string;
  mime_type: string;
  file_size?: number;
  processing_status?: "UPLOADED" | "PROCESSING" | "PROCESSED" | "FAILED" | string;
  extracted_text?: string;
  page_count?: number | null;
  checksum?: string | null;
  chunks_json?: Array<Record<string, unknown>> | null;
  metadata_json?: Record<string, unknown> | null;
  extracted_entities?: ExtractedEntities;
  created_at?: string;
}

export interface Document {
  id: string;
  case_id: string;
  file_name: string;
  file_path: string;
  file_size: number;
  mime_type: string;
  category: "evidence" | "petition" | "order" | "notice" | string;
  ocr_status: "pending" | "completed" | "failed";
  extracted_text?: string;
  created_at: string;
}

// ── Timeline & Notes ────────────────────────────────────────────────────────

export interface TimelineEvent {
  id: string;
  case_id: string;
  event_date: string;
  title: string;
  description?: string;
  evidence_id?: string;
  created_at: string;
}

export interface Note {
  id: string;
  case_id: string;
  title: string;
  content: string;
  tags?: string[];
  created_at: string;
  updated_at?: string;
}

// ── Chat & Research ─────────────────────────────────────────────────────────

export type MessageRole = "user" | "assistant";

export interface Citation {
  section: string;
  act: string;
  text?: string;
  is_verified?: boolean;
  gazette_url?: string;
  source_url?: string;
}

export interface ChatMessage {
  id: string;
  role: MessageRole;
  content: string;
  citations?: Citation[];
  timestamp: string;
}

export interface AISession {
  id: string;
  user_id: string;
  case_id?: string;
  title: string;
  created_at: string;
  messages?: ChatMessage[];
}

export interface ChatResponse {
  reply: string;
  response?: string;
  citations?: Citation[];
  sources?: any[];
  follow_up_questions?: string[];
}

export interface LegalSearchCitation {
  act: string;
  section_number: string;
  section_title: string;
  relevance_snippet: string;
  source_url: string;
  valid?: boolean;
  supported?: boolean;
  confidence?: number;
  issues?: string[];
}

export interface LegalSearchSource {
  chunk_id: string;
  title: string;
  act_name: string;
  section_number: string;
  section_title: string;
  snippet: string;
  rrf_score: number;
  dense_score?: number | null;
  sparse_score?: number | null;
}

export interface LegalSearchResponse {
  query: string;
  answer: string;
  citations: LegalSearchCitation[];
  sources: LegalSearchSource[];
  confidence: "high" | "medium" | "low";
  in_corpus: boolean;
  ood: boolean;
  query_rewritten: boolean;
  rewritten_query: string;
  retrieval_mode: string;
  latency_ms: number;
  disclaimer: string;
  grounding_status: "grounded" | "needs_repair" | "unsupported" | string;
  citation_validation?: Record<string, unknown>;
  grounding_warnings?: string[];
}

// ── Action Plan & Drafting ──────────────────────────────────────────────────

export interface ActionPlanStep {
  step: number;
  title: string;
  description: string;
  status?: "pending" | "in_progress" | "done" | "completed" | "PENDING" | "IN_PROGRESS" | "COMPLETED" | string;
}

export interface ActionPlan {
  id?: string;
  case_id: string;
  plan_status?: "generating" | "generated" | "failed" | string;
  status?: string;
  steps: ActionPlanStep[];
}

export interface GeneratedDocument {
  id: string;
  case_id: string;
  template_type: "legal_notice" | "complaint_draft" | "written_statement" | "case_summary" | string;
  doc_type?: string;
  title: string;
  content: string;
  file_path_pdf?: string;
  created_at?: string;
}
