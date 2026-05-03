import type { FormEvent, ReactElement } from "react";
import { useEffect, useMemo, useState } from "react";

import { ApiClientError, backendApiClient } from "../api/client";
import type {
  AccessProfile,
  DocumentChunkResponse,
  DocumentResponse,
  ErrorEnvelope,
  IngestionDocumentResponse,
  IngestionJobStatusResponse
} from "../api/contracts";
import type { BootstrapLoadState } from "../app/useBootstrap";

type OperatorLoadState = "idle" | "loading" | "success" | "error";
type DocumentInspectionState = "idle" | "loading" | "success" | "error";

/**
 * Operator console page props.
 */
export interface OperatorConsolePageProps {
  bootstrapState: BootstrapLoadState;
}

interface ParsedApiError {
  message: string;
  envelope: ErrorEnvelope | null;
}

interface DocumentInspectionSnapshot {
  outcome: IngestionDocumentResponse;
  document: DocumentResponse;
  chunks: DocumentChunkResponse[];
}

/**
 * Render the feature-flagged ingestion console and document inspection workflow.
 *
 * @param props The backend bootstrap state for the page.
 * @returns The operator console page.
 */
export function OperatorConsolePage(props: OperatorConsolePageProps): ReactElement {
  const { bootstrapState } = props;
  const isOperatorConsoleEnabled =
    bootstrapState.snapshot?.isOperatorConsoleUiEnabled ?? false;
  const [jobs, setJobs] = useState<IngestionJobStatusResponse[]>([]);
  const [selectedJobId, setSelectedJobId] = useState("");
  const [jobState, setJobState] = useState<OperatorLoadState>("idle");
  const [jobError, setJobError] = useState<ErrorEnvelope | null>(null);
  const [jobErrorMessage, setJobErrorMessage] = useState<string | null>(null);
  const [connector, setConnector] = useState("google_drive");
  const [mode, setMode] = useState("incremental");
  const [accessProfiles, setAccessProfiles] = useState<AccessProfile[]>([]);
  const [selectedAccessProfileId, setSelectedAccessProfileId] = useState("");
  const [inspectionState, setInspectionState] =
    useState<DocumentInspectionState>("idle");
  const [inspectionSnapshot, setInspectionSnapshot] =
    useState<DocumentInspectionSnapshot | null>(null);
  const [inspectionError, setInspectionError] = useState<ErrorEnvelope | null>(null);
  const [inspectionErrorMessage, setInspectionErrorMessage] = useState<string | null>(
    null
  );

  const selectedJob = useMemo(
    () => jobs.find((job) => job.job_id === selectedJobId) ?? jobs[0] ?? null,
    [jobs, selectedJobId]
  );

  useEffect(() => {
    if (!isOperatorConsoleEnabled) {
      return;
    }
    void loadOperatorState();
  }, [isOperatorConsoleEnabled]);

  /**
   * Load current operator state from backend APIs.
   *
   * @returns Promise that resolves once the page state has been refreshed.
   */
  async function loadOperatorState(): Promise<void> {
    setJobState("loading");
    setJobError(null);
    setJobErrorMessage(null);
    try {
      const [jobList, profileList] = await Promise.all([
        backendApiClient.listIngestionJobs(),
        backendApiClient.listAccessProfiles()
      ]);
      setJobs(jobList.jobs);
      setSelectedJobId((currentJobId) => {
        if (currentJobId && jobList.jobs.some((job) => job.job_id === currentJobId)) {
          return currentJobId;
        }
        return jobList.jobs[0]?.job_id ?? "";
      });
      setAccessProfiles(profileList.profiles);
      setSelectedAccessProfileId((currentProfileId) => {
        if (
          currentProfileId &&
          profileList.profiles.some(
            (profile) => profile.access_profile_id === currentProfileId
          )
        ) {
          return currentProfileId;
        }
        return profileList.profiles[0]?.access_profile_id ?? "";
      });
      setJobState("success");
    } catch (error) {
      const parsedError = parseApiError(error);
      setJobState("error");
      setJobError(parsedError.envelope);
      setJobErrorMessage(parsedError.message);
    }
  }

  /**
   * Create a new ingestion validation job through the backend.
   *
   * @param event The job form submission event.
   * @returns Promise that resolves once the created job has been loaded.
   */
  async function handleCreateJob(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setJobState("loading");
    setJobError(null);
    setJobErrorMessage(null);
    setInspectionState("idle");
    setInspectionSnapshot(null);
    try {
      const createdJob = await backendApiClient.createIngestionJob({
        connector,
        mode
      });
      const status = await backendApiClient.getIngestionJob(createdJob.job_id);
      const jobList = await backendApiClient.listIngestionJobs();
      setJobs(jobList.jobs.length > 0 ? jobList.jobs : [status]);
      setSelectedJobId(status.job_id);
      setJobState("success");
    } catch (error) {
      const parsedError = parseApiError(error);
      setJobState("error");
      setJobError(parsedError.envelope);
      setJobErrorMessage(parsedError.message);
    }
  }

  /**
   * Load backend-backed document metadata and chunk drilldown for an ingestion outcome.
   *
   * @param outcome The selected ingestion document outcome.
   * @returns Promise that resolves once inspection state is updated.
   */
  async function handleInspectDocument(
    outcome: IngestionDocumentResponse
  ): Promise<void> {
    if (!selectedAccessProfileId) {
      setInspectionState("error");
      setInspectionError(null);
      setInspectionErrorMessage("Select an access profile before inspecting a document.");
      return;
    }

    setInspectionState("loading");
    setInspectionSnapshot(null);
    setInspectionError(null);
    setInspectionErrorMessage(null);

    try {
      const [document, chunks] = await Promise.all([
        backendApiClient.getDocument(outcome.document_id, selectedAccessProfileId),
        backendApiClient.listDocumentChunks(outcome.document_id, selectedAccessProfileId)
      ]);
      setInspectionSnapshot({ outcome, document, chunks });
      setInspectionState("success");
    } catch (error) {
      const parsedError = parseApiError(error);
      setInspectionState("error");
      setInspectionError(parsedError.envelope);
      setInspectionErrorMessage(parsedError.message);
    }
  }

  if (bootstrapState.isLoading) {
    return (
      <section className="page-stack" aria-live="polite">
        <PageHeader />
        <StatePanel title="Loading">
          <p>Loading backend bootstrap state before exposing the operator console.</p>
        </StatePanel>
      </section>
    );
  }

  if (bootstrapState.errorMessage) {
    return (
      <section className="page-stack" aria-live="polite">
        <PageHeader />
        <StatePanel title="Error" variant="error">
          <p>{bootstrapState.errorMessage}</p>
          <button
            className="secondary-button"
            onClick={() => {
              void bootstrapState.reload();
            }}
            type="button"
          >
            Retry
          </button>
        </StatePanel>
      </section>
    );
  }

  if (!isOperatorConsoleEnabled) {
    return (
      <section className="page-stack">
        <PageHeader />
        <StatePanel title="Feature Flag Disabled">
          <p>
            <code>enable_operator_console_ui</code> is currently disabled. Operator
            console entry points stay hidden until the backend flag is enabled.
          </p>
        </StatePanel>
      </section>
    );
  }

  return (
    <section className="page-stack">
      <PageHeader />
      <section className="operator-layout" aria-label="Operator ingestion console">
        <form className="query-form" onSubmit={handleCreateJob}>
          <div className="form-row">
            <label htmlFor="connector">Connector</label>
            <select
              id="connector"
              onChange={(event) => {
                setConnector(event.target.value);
              }}
              value={connector}
            >
              <option value="google_drive">google_drive</option>
            </select>
          </div>
          <div className="form-row">
            <label htmlFor="ingestion-mode">Mode</label>
            <select
              id="ingestion-mode"
              onChange={(event) => {
                setMode(event.target.value);
              }}
              value={mode}
            >
              <option value="incremental">incremental</option>
              <option value="full">full</option>
            </select>
          </div>
          <div className="form-row">
            <label htmlFor="operator-access-profile">Inspection access profile</label>
            <select
              disabled={accessProfiles.length === 0}
              id="operator-access-profile"
              onChange={(event) => {
                setSelectedAccessProfileId(event.target.value);
              }}
              value={selectedAccessProfileId}
            >
              {accessProfiles.map((profile) => (
                <option
                  key={profile.access_profile_id}
                  value={profile.access_profile_id}
                >
                  {profile.display_name}
                </option>
              ))}
            </select>
          </div>
          <div className="button-row">
            <button
              className="primary-button"
              disabled={jobState === "loading"}
              type="submit"
            >
              Start job
            </button>
            <button
              className="secondary-button"
              disabled={jobState === "loading"}
              onClick={() => {
                void loadOperatorState();
              }}
              type="button"
            >
              Refresh
            </button>
          </div>
        </form>

        <div className="result-column" aria-live="polite">
          <JobStatusPanel
            error={jobError}
            errorMessage={jobErrorMessage}
            jobs={jobs}
            onInspectDocument={handleInspectDocument}
            onSelectJob={setSelectedJobId}
            selectedJob={selectedJob}
            selectedJobId={selectedJobId}
            state={jobState}
          />
          <DocumentInspectionPanel
            error={inspectionError}
            errorMessage={inspectionErrorMessage}
            snapshot={inspectionSnapshot}
            state={inspectionState}
          />
        </div>
      </section>
    </section>
  );
}

/**
 * Render the operator console page header.
 *
 * @returns The heading and operator workflow context.
 */
function PageHeader(): ReactElement {
  return (
    <header className="page-header">
      <p className="eyebrow">Operator Console</p>
      <h2>Ingestion jobs and document inspection</h2>
      <p className="lede">
        Monitor connector-backed ingestion outcomes, inspect failed item envelopes,
        and open backend-authorized document and chunk drilldowns.
      </p>
    </header>
  );
}

interface StatePanelProps {
  title: string;
  variant?: "error" | "warning";
  children: ReactElement | ReactElement[];
}

/**
 * Render a reusable state panel.
 *
 * @param props The state panel title, variant, and content.
 * @returns The formatted state panel.
 */
function StatePanel(props: StatePanelProps): ReactElement {
  const { children, title, variant } = props;
  const variantClass = variant ? ` state-panel-${variant}` : "";

  return (
    <section className={`state-panel${variantClass}`}>
      <p className="panel-title">{title}</p>
      {children}
    </section>
  );
}

interface JobStatusPanelProps {
  state: OperatorLoadState;
  jobs: IngestionJobStatusResponse[];
  selectedJobId: string;
  selectedJob: IngestionJobStatusResponse | null;
  error: ErrorEnvelope | null;
  errorMessage: string | null;
  onSelectJob: (jobId: string) => void;
  onInspectDocument: (outcome: IngestionDocumentResponse) => Promise<void>;
}

/**
 * Render ingestion job list and selected job outcomes.
 *
 * @param props The current job load state and selected job.
 * @returns The ingestion job status panel.
 */
function JobStatusPanel(props: JobStatusPanelProps): ReactElement {
  const {
    error,
    errorMessage,
    jobs,
    onInspectDocument,
    onSelectJob,
    selectedJob,
    selectedJobId,
    state
  } = props;

  if (state === "loading") {
    return (
      <StatePanel title="Loading">
        <p>Loading ingestion job status from the backend.</p>
      </StatePanel>
    );
  }

  if (state === "error") {
    return (
      <StatePanel title="Ingestion Error" variant="error">
        <p>{errorMessage ?? "The ingestion job request failed."}</p>
        {error ? <ErrorEnvelopeBlock envelope={error} /> : <></>}
      </StatePanel>
    );
  }

  if (!selectedJob) {
    return (
      <StatePanel title="No Jobs">
        <p>Start an ingestion validation job to inspect connector outcomes.</p>
      </StatePanel>
    );
  }

  return (
    <section className="answer-panel">
      <div className="answer-header">
        <p className="panel-title">Ingestion Job</p>
        <span className={`status-pill status-pill-${selectedJob.status}`}>
          {selectedJob.status}
        </span>
      </div>
      <div className="form-row compact-select">
        <label htmlFor="job-select">Job</label>
        <select
          id="job-select"
          onChange={(event) => {
            onSelectJob(event.target.value);
          }}
          value={selectedJobId}
        >
          {jobs.map((job) => (
            <option key={job.job_id} value={job.job_id}>
              {job.created_at} / {job.status}
            </option>
          ))}
        </select>
      </div>
      <dl className="answer-meta">
        <div>
          <dt>Job ID</dt>
          <dd>{selectedJob.job_id}</dd>
        </div>
        <div>
          <dt>Connector</dt>
          <dd>{selectedJob.connector}</dd>
        </div>
        <div>
          <dt>Source cursor</dt>
          <dd>{selectedJob.source_cursor ?? "No cursor returned."}</dd>
        </div>
        <div>
          <dt>Documents seen</dt>
          <dd>{selectedJob.documents_seen}</dd>
        </div>
      </dl>
      {selectedJob.errors.length > 0 ? (
        <div className="error-stack">
          {selectedJob.errors.map((item) => (
            <ErrorEnvelopeBlock
              envelope={item}
              key={`${item.error_code}:${item.message}`}
            />
          ))}
        </div>
      ) : null}
      <DocumentOutcomeList
        documents={selectedJob.documents}
        onInspectDocument={onInspectDocument}
      />
    </section>
  );
}

interface DocumentOutcomeListProps {
  documents: IngestionDocumentResponse[];
  onInspectDocument: (outcome: IngestionDocumentResponse) => Promise<void>;
}

/**
 * Render document-level ingestion outcomes with inspection actions.
 *
 * @param props The document outcomes and inspection callback.
 * @returns The document outcome list.
 */
function DocumentOutcomeList(props: DocumentOutcomeListProps): ReactElement {
  const { documents, onInspectDocument } = props;

  if (documents.length === 0) {
    return (
      <div className="citation-list-empty">
        <p>No document outcomes were recorded for this job.</p>
      </div>
    );
  }

  return (
    <div className="document-outcome-list">
      {documents.map((document) => (
        <article className="document-outcome-row" key={document.document_id}>
          <div>
            <div className="answer-header">
              <p className="citation-title">{document.title}</p>
              <span className={`status-pill status-pill-${document.status}`}>
                {document.status}
              </span>
            </div>
            <p className="citation-meta">
              {document.document_id} / {document.external_id}
            </p>
            <p className="citation-meta">
              {document.mime_type || "unknown type"} / {document.document_version || "no version"}
            </p>
            <p className="citation-meta">
              {document.source_path || "No source path"} / permissions{" "}
              {document.permissions_status || "unknown"}
            </p>
            {document.error ? <ErrorEnvelopeBlock envelope={document.error} /> : null}
          </div>
          <button
            className="secondary-button compact-button"
            onClick={() => {
              void onInspectDocument(document);
            }}
            type="button"
          >
            Inspect
          </button>
        </article>
      ))}
    </div>
  );
}

interface DocumentInspectionPanelProps {
  state: DocumentInspectionState;
  snapshot: DocumentInspectionSnapshot | null;
  error: ErrorEnvelope | null;
  errorMessage: string | null;
}

/**
 * Render backend-backed document metadata and chunk inspection.
 *
 * @param props The document inspection load state and payload.
 * @returns The document inspection panel.
 */
function DocumentInspectionPanel(props: DocumentInspectionPanelProps): ReactElement {
  const { error, errorMessage, snapshot, state } = props;

  if (state === "loading") {
    return (
      <StatePanel title="Loading Document">
        <p>Fetching authorized document metadata and chunks from the backend.</p>
      </StatePanel>
    );
  }

  if (state === "error") {
    return (
      <StatePanel title="Document Error" variant="error">
        <p>{errorMessage ?? "The document inspection request failed."}</p>
        {error ? <ErrorEnvelopeBlock envelope={error} /> : <></>}
      </StatePanel>
    );
  }

  if (state === "success" && snapshot) {
    return (
      <section className="document-panel">
        <div className="answer-header">
          <p className="panel-title">Document Inspection</p>
          <span className="count-pill">{snapshot.chunks.length} chunks</span>
        </div>
        <dl className="document-meta">
          <div>
            <dt>Title</dt>
            <dd>{snapshot.document.title}</dd>
          </div>
          <div>
            <dt>Source</dt>
            <dd>{snapshot.document.source}</dd>
          </div>
          <div>
            <dt>Document</dt>
            <dd>{snapshot.document.document_id}</dd>
          </div>
          <div>
            <dt>Content hash</dt>
            <dd>{snapshot.document.content_hash}</dd>
          </div>
          <div>
            <dt>Ingestion version</dt>
            <dd>{snapshot.outcome.document_version || "No version recorded."}</dd>
          </div>
        </dl>
        <div className="chunk-list">
          {snapshot.chunks.map((chunk) => (
            <div className="chunk-row" key={chunk.chunk_id}>
              <span>{chunk.chunk_id}</span>
              <span>{chunk.section_path}</span>
              <span>{chunk.page_or_sheet_ref ?? "no page"}</span>
            </div>
          ))}
        </div>
        {snapshot.chunks.map((chunk) => (
          <article className="chunk-detail" key={`${chunk.chunk_id}:detail`}>
            <p className="citation-title">{chunk.title}</p>
            <p className="citation-meta">
              {chunk.section_path}
              {chunk.page_or_sheet_ref ? ` / ${chunk.page_or_sheet_ref}` : ""}
            </p>
            <p className="citation-meta">
              {chunk.token_count} tokens / {chunk.content_hash}
            </p>
            <p className="snippet-text">{chunk.text_snippet}</p>
          </article>
        ))}
      </section>
    );
  }

  return (
    <StatePanel title="Document Inspection">
      <p>Select an ingestion document outcome to load backend metadata and chunks.</p>
    </StatePanel>
  );
}

interface ErrorEnvelopeBlockProps {
  envelope: ErrorEnvelope;
}

/**
 * Render an AI-friendly error envelope for operator workflows.
 *
 * @param props The error envelope to display.
 * @returns The formatted error envelope block.
 */
function ErrorEnvelopeBlock(props: ErrorEnvelopeBlockProps): ReactElement {
  const { envelope } = props;
  const contextEntries = Object.entries(envelope.context);

  return (
    <dl className="error-envelope">
      <div>
        <dt>Code</dt>
        <dd>{envelope.error_code}</dd>
      </div>
      <div>
        <dt>Message</dt>
        <dd>{envelope.message}</dd>
      </div>
      <div>
        <dt>Cause</dt>
        <dd>{envelope.cause}</dd>
      </div>
      <div>
        <dt>Fix</dt>
        <dd>{envelope.suggested_fix}</dd>
      </div>
      <div>
        <dt>Retryable</dt>
        <dd>{envelope.retryable ? "yes" : "no"}</dd>
      </div>
      {contextEntries.length > 0 ? (
        <div>
          <dt>Context</dt>
          <dd>{contextEntries.map(([key, value]) => `${key}: ${String(value)}`).join("; ")}</dd>
        </div>
      ) : null}
    </dl>
  );
}

/**
 * Parse backend or network errors into a display-ready shape.
 *
 * @param error The thrown request error.
 * @returns The parsed error message and optional AI-friendly envelope.
 */
function parseApiError(error: unknown): ParsedApiError {
  if (error instanceof ApiClientError) {
    const envelope = extractErrorEnvelope(error.responseBody);
    return {
      envelope,
      message: envelope?.message ?? `${error.message} Status ${error.status}.`
    };
  }
  if (error instanceof Error) {
    return {
      envelope: null,
      message: error.message
    };
  }
  return {
    envelope: null,
    message: "The backend request failed."
  };
}

/**
 * Extract an AI-friendly error envelope from a serialized HTTP error response.
 *
 * @param responseBody The raw response body from the backend.
 * @returns The parsed error envelope when present.
 */
function extractErrorEnvelope(responseBody: string): ErrorEnvelope | null {
  try {
    const parsedBody = JSON.parse(responseBody) as { detail?: unknown };
    const detail = parsedBody.detail;
    if (!isErrorEnvelope(detail)) {
      return null;
    }
    return detail;
  } catch {
    return null;
  }
}

/**
 * Check whether an unknown payload has the error envelope fields.
 *
 * @param value The value to inspect.
 * @returns True when the value is an error envelope.
 */
function isErrorEnvelope(value: unknown): value is ErrorEnvelope {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const candidate = value as Partial<ErrorEnvelope>;
  return (
    typeof candidate.error_code === "string" &&
    typeof candidate.message === "string" &&
    typeof candidate.cause === "string" &&
    typeof candidate.suggested_fix === "string" &&
    typeof candidate.retryable === "boolean"
  );
}
