import type {
  AccessProfileListResponse,
  DocumentChunkResponse,
  DocumentResponse,
  FeatureFlagListResponse,
  HealthResponse,
  IngestionJobCreateRequest,
  IngestionJobCreateResponse,
  IngestionJobListResponse,
  IngestionJobStatusResponse,
  QueryRequest,
  QueryResponse
} from "./contracts";
import { frontendRuntimeConfig, type FrontendRuntimeConfig } from "../config/runtime";

/**
 * Structured client error raised for non-2xx backend responses.
 */
export class ApiClientError extends Error {
  status: number;
  responseBody: string;

  /**
   * Create a typed API client error.
   *
   * @param message The human-readable failure summary.
   * @param status The backend HTTP status code.
   * @param responseBody The raw backend response body.
   */
  constructor(message: string, status: number, responseBody: string) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.responseBody = responseBody;
  }
}

/**
 * Typed backend API client shared by the SPA shell.
 */
export class BackendApiClient {
  private readonly baseUrl: string;

  /**
   * Create a typed backend API client.
   *
   * @param runtimeConfig The local frontend runtime configuration.
   */
  constructor(runtimeConfig: FrontendRuntimeConfig) {
    this.baseUrl = `${runtimeConfig.apiBaseUrl}/`;
  }

  /**
   * Load backend health details for shell connectivity checks.
   *
   * @returns The typed backend health payload.
   */
  async getHealth(): Promise<HealthResponse> {
    return this.request<HealthResponse>("health");
  }

  /**
   * Load persisted backend feature flags for UI gating.
   *
   * @returns The typed feature-flag list payload.
   */
  async listFeatureFlags(): Promise<FeatureFlagListResponse> {
    return this.request<FeatureFlagListResponse>("feature-flags");
  }

  /**
   * Load selectable backend-managed access profiles.
   *
   * @returns The typed access-profile list payload.
   */
  async listAccessProfiles(): Promise<AccessProfileListResponse> {
    return this.request<AccessProfileListResponse>("access-profiles");
  }

  /**
   * Send a future grounded query request through FastAPI.
   *
   * @param payload The typed query request payload.
   * @returns The typed grounded query response payload.
   */
  async runQuery(payload: QueryRequest): Promise<QueryResponse> {
    return this.request<QueryResponse>("queries", {
      body: JSON.stringify(payload),
      headers: {
        "Content-Type": "application/json"
      },
      method: "POST"
    });
  }

  /**
   * Load known operator ingestion jobs from the backend process.
   *
   * @returns The typed ingestion job list payload.
   */
  async listIngestionJobs(): Promise<IngestionJobListResponse> {
    return this.request<IngestionJobListResponse>("ingestion/jobs");
  }

  /**
   * Start a connector-backed ingestion validation job.
   *
   * @param payload The typed ingestion job creation request.
   * @returns The compact created job payload.
   */
  async createIngestionJob(
    payload: IngestionJobCreateRequest
  ): Promise<IngestionJobCreateResponse> {
    return this.request<IngestionJobCreateResponse>("ingestion/jobs", {
      body: JSON.stringify(payload),
      headers: {
        "Content-Type": "application/json"
      },
      method: "POST"
    });
  }

  /**
   * Load one operator ingestion job status payload.
   *
   * @param jobId The ingestion job identifier.
   * @returns The typed ingestion job status payload.
   */
  async getIngestionJob(jobId: string): Promise<IngestionJobStatusResponse> {
    return this.request<IngestionJobStatusResponse>(`ingestion/jobs/${jobId}`);
  }

  /**
   * Load authorized document metadata for drilldown.
   *
   * @param documentId The indexed document identifier.
   * @param accessProfileId The selected backend-managed access profile id.
   * @returns The typed document drilldown payload.
   */
  async getDocument(
    documentId: string,
    accessProfileId: string
  ): Promise<DocumentResponse> {
    const queryParams = new URLSearchParams({ access_profile_id: accessProfileId });
    return this.request<DocumentResponse>(`documents/${documentId}?${queryParams.toString()}`);
  }

  /**
   * Load authorized chunk metadata for document drilldown.
   *
   * @param documentId The indexed document identifier.
   * @param accessProfileId The selected backend-managed access profile id.
   * @returns The typed chunk drilldown payload.
   */
  async listDocumentChunks(
    documentId: string,
    accessProfileId: string
  ): Promise<DocumentChunkResponse[]> {
    const queryParams = new URLSearchParams({ access_profile_id: accessProfileId });
    return this.request<DocumentChunkResponse[]>(
      `documents/${documentId}/chunks?${queryParams.toString()}`
    );
  }

  /**
   * Perform one JSON request against the configured backend.
   *
   * @param path The API path relative to the backend base URL.
   * @param init The request configuration.
   * @returns The parsed typed JSON response.
   */
  private async request<ResponseType>(
    path: string,
    init: RequestInit = {}
  ): Promise<ResponseType> {
    const response = await fetch(new URL(path, this.baseUrl), init);
    if (!response.ok) {
      throw new ApiClientError(
        `Backend request failed for ${path}.`,
        response.status,
        await response.text()
      );
    }
    return (await response.json()) as ResponseType;
  }
}

export const backendApiClient = new BackendApiClient(frontendRuntimeConfig);
