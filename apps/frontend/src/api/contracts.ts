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
 * Supported query modes exposed by the future product query page.
 */
export type QueryMode = "auto" | "deterministic" | "agentic";

/**
 * Future product query request contract.
 */
export interface QueryRequest {
  question: string;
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
