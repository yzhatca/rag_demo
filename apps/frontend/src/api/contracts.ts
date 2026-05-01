/**
 * Structured backend error envelope.
 */
export interface ErrorEnvelope {
  error_code: string;
  message: string;
  cause: string;
  suggested_fix: string;
  retryable: boolean;
  context: Record<string, unknown>;
}

/**
 * Provider-readiness payload returned by the backend health endpoint.
 */
export interface ProviderReadiness {
  provider_name: string;
  feature_enabled: boolean;
  ready: boolean;
  auth_configured: boolean;
  reachable: boolean;
  synthesis_model: string;
  reasoning_model_default: string;
  reasoning_model_cost_optimized: string;
  selection_policy: string;
  error: ErrorEnvelope | null;
}

/**
 * Typed health payload returned by `/health`.
 */
export interface HealthResponse {
  status: string;
  service: string;
  environment: string;
  providers: ProviderReadiness[];
  errors: ErrorEnvelope[];
}

/**
 * Persisted feature-flag payload returned by `/feature-flags`.
 */
export interface FeatureFlag {
  flag_key: string;
  owner: string;
  description: string;
  default_enabled: boolean;
  current_enabled: boolean;
  created_at: string;
  updated_at: string;
}

/**
 * List wrapper for the feature-flag endpoint.
 */
export interface FeatureFlagListResponse {
  flags: FeatureFlag[];
}

/**
 * Safe backend-managed local access profile for product query selection.
 */
export interface AccessProfile {
  access_profile_id: string;
  display_name: string;
  description: string;
  tenant_id: string;
  source_systems: string[];
}

/**
 * List wrapper for selectable local access profiles.
 */
export interface AccessProfileListResponse {
  profiles: AccessProfile[];
}

/**
 * Supported query modes exposed by the future product query page.
 */
export type QueryMode = "auto" | "deterministic" | "agentic";

/**
 * Future product query request contract.
 */
export interface QueryRequest {
  question: string;
  access_profile_id: string;
  mode: QueryMode;
  filters: Record<string, unknown>;
  top_k: number;
  include_trace_summary: boolean;
}

/**
 * Citation payload returned by future grounded query responses.
 */
export interface Citation {
  document_id: string;
  chunk_id: string;
  title: string;
  score: number;
  source_system: string;
  section_path: string;
  page_or_sheet_ref: string | null;
  evidence_snippet?: string | null;
}

/**
 * Future grounded query response contract.
 */
export interface QueryResponse {
  answer: string;
  route: "deterministic" | "agentic";
  confidence: number;
  citations: Citation[];
  trace_summary: string | null;
  errors: ErrorEnvelope[];
}

/**
 * Request payload used to start an operator ingestion validation job.
 */
export interface IngestionJobCreateRequest {
  connector: string;
  mode: string;
}

/**
 * Compact response returned when an ingestion job is created.
 */
export interface IngestionJobCreateResponse {
  job_id: string;
  status: string;
  connector: string;
  created_at: string;
}

/**
 * Per-document ingestion outcome returned by the operator ingestion APIs.
 */
export interface IngestionDocumentResponse {
  document_id: string;
  external_id: string;
  title: string;
  status: string;
  document_version: string;
  source_path: string;
  mime_type: string;
  modified_time: string;
  permissions_ref: string;
  permissions_status: string;
  metadata: Record<string, unknown>;
  error: ErrorEnvelope | null;
}

/**
 * Ingestion job status and outcome payload.
 */
export interface IngestionJobStatusResponse {
  job_id: string;
  status: string;
  connector: string;
  created_at: string;
  source_cursor: string | null;
  documents_seen: number;
  documents: IngestionDocumentResponse[];
  errors: ErrorEnvelope[];
}

/**
 * List wrapper for operator ingestion jobs.
 */
export interface IngestionJobListResponse {
  jobs: IngestionJobStatusResponse[];
}

/**
 * Document drilldown metadata returned by `/documents/{id}`.
 */
export interface DocumentResponse {
  document_id: string;
  title: string;
  source: string;
  content_hash: string;
  metadata: Record<string, unknown>;
}

/**
 * Chunk drilldown metadata returned by `/documents/{id}/chunks`.
 */
export interface DocumentChunkResponse {
  chunk_id: string;
  document_id: string;
  title: string;
  section_path: string;
  page_or_sheet_ref: string | null;
  token_count: number;
  content_hash: string;
  text_snippet: string;
  metadata: Record<string, unknown>;
}
