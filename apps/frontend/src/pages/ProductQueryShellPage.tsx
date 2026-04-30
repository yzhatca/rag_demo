import type { FormEvent, ReactElement } from "react";
import { useEffect, useMemo, useState } from "react";

import { ApiClientError, backendApiClient } from "../api/client";
import type {
  AccessProfile,
  Citation,
  DocumentChunkResponse,
  DocumentResponse,
  ErrorEnvelope,
  QueryMode,
  QueryResponse
} from "../api/contracts";
import type { BootstrapLoadState } from "../app/useBootstrap";

type QueryViewState = "idle" | "loading" | "success" | "no-evidence" | "error";
type DrilldownViewState = "idle" | "loading" | "success" | "error";

/**
 * Product query shell page props.
 */
export interface ProductQueryShellPageProps {
  bootstrapState: BootstrapLoadState;
}

interface DocumentDrilldownSnapshot {
  citation: Citation;
  document: DocumentResponse;
  chunks: DocumentChunkResponse[];
}

interface ParsedApiError {
  message: string;
  envelope: ErrorEnvelope | null;
}

/**
 * Render the feature-flagged product query workflow.
 *
 * @param props The backend bootstrap state for the page.
 * @returns The product query page.
 */
export function ProductQueryShellPage(
  props: ProductQueryShellPageProps
): ReactElement {
  const { bootstrapState } = props;
  const isProductQueryEnabled =
    bootstrapState.snapshot?.isProductQueryUiEnabled ?? false;
  const [accessProfiles, setAccessProfiles] = useState<AccessProfile[]>([]);
  const [selectedAccessProfileId, setSelectedAccessProfileId] = useState("");
  const [profileErrorMessage, setProfileErrorMessage] = useState<string | null>(null);
  const [isLoadingProfiles, setIsLoadingProfiles] = useState(false);
  const [question, setQuestion] = useState("");
  const [mode, setMode] = useState<QueryMode>("auto");
  const [topK, setTopK] = useState(5);
  const [queryState, setQueryState] = useState<QueryViewState>("idle");
  const [queryResponse, setQueryResponse] = useState<QueryResponse | null>(null);
  const [queryError, setQueryError] = useState<ErrorEnvelope | null>(null);
  const [queryErrorMessage, setQueryErrorMessage] = useState<string | null>(null);
  const [drilldownState, setDrilldownState] =
    useState<DrilldownViewState>("idle");
  const [drilldownSnapshot, setDrilldownSnapshot] =
    useState<DocumentDrilldownSnapshot | null>(null);
  const [drilldownError, setDrilldownError] = useState<ErrorEnvelope | null>(null);
  const [drilldownErrorMessage, setDrilldownErrorMessage] = useState<string | null>(
    null
  );

  const selectedProfile = useMemo(
    () =>
      accessProfiles.find(
        (profile) => profile.access_profile_id === selectedAccessProfileId
      ) ?? null,
    [accessProfiles, selectedAccessProfileId]
  );

  useEffect(() => {
    if (!isProductQueryEnabled) {
      return;
    }

    let isActive = true;

    /**
     * Load selectable profiles through the backend profile endpoint.
     *
     * @returns Promise that resolves once profile state is updated.
     */
    async function loadAccessProfiles(): Promise<void> {
      setIsLoadingProfiles(true);
      try {
        const response = await backendApiClient.listAccessProfiles();
        if (!isActive) {
          return;
        }
        setAccessProfiles(response.profiles);
        setSelectedAccessProfileId((currentProfileId) => {
          if (currentProfileId) {
            return currentProfileId;
          }
          return response.profiles[0]?.access_profile_id ?? "";
        });
        setProfileErrorMessage(null);
      } catch (error) {
        if (!isActive) {
          return;
        }
        setProfileErrorMessage(parseApiError(error).message);
      } finally {
        if (isActive) {
          setIsLoadingProfiles(false);
        }
      }
    }

    void loadAccessProfiles();

    return () => {
      isActive = false;
    };
  }, [isProductQueryEnabled]);

  /**
   * Submit a grounded product query through the FastAPI backend.
   *
   * @param event The form submission event.
   * @returns Promise that resolves once query state is updated.
   */
  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    const trimmedQuestion = question.trim();
    if (!trimmedQuestion) {
      setQueryState("error");
      setQueryError(null);
      setQueryErrorMessage("Enter a question before submitting.");
      return;
    }
    if (!selectedAccessProfileId) {
      setQueryState("error");
      setQueryError(null);
      setQueryErrorMessage("Select an access profile before submitting.");
      return;
    }

    setQueryState("loading");
    setQueryResponse(null);
    setQueryError(null);
    setQueryErrorMessage(null);
    setDrilldownState("idle");
    setDrilldownSnapshot(null);
    setDrilldownError(null);
    setDrilldownErrorMessage(null);

    try {
      const response = await backendApiClient.runQuery({
        access_profile_id: selectedAccessProfileId,
        filters: {},
        include_trace_summary: true,
        mode,
        question: trimmedQuestion,
        top_k: topK
      });
      setQueryResponse(response);
      if (isNoEvidenceResponse(response)) {
        setQueryState("no-evidence");
        setQueryError(response.errors[0] ?? null);
        setQueryErrorMessage(firstErrorMessage(response.errors));
        return;
      }
      if (response.errors.length > 0) {
        setQueryState("error");
        setQueryError(response.errors[0]);
        setQueryErrorMessage(firstErrorMessage(response.errors));
        return;
      }
      setQueryState("success");
    } catch (error) {
      const parsedError = parseApiError(error);
      setQueryState("error");
      setQueryError(parsedError.envelope);
      setQueryErrorMessage(parsedError.message);
    }
  }

  /**
   * Load authorized document and chunk context for a selected citation.
   *
   * @param citation The citation selected for drilldown.
   * @returns Promise that resolves once drilldown state is updated.
   */
  async function handleCitationDrilldown(citation: Citation): Promise<void> {
    if (!selectedAccessProfileId) {
      setDrilldownState("error");
      setDrilldownError(null);
      setDrilldownErrorMessage("Select an access profile before opening evidence.");
      return;
    }

    setDrilldownState("loading");
    setDrilldownSnapshot(null);
    setDrilldownError(null);
    setDrilldownErrorMessage(null);

    try {
      const [document, chunks] = await Promise.all([
        backendApiClient.getDocument(citation.document_id, selectedAccessProfileId),
        backendApiClient.listDocumentChunks(
          citation.document_id,
          selectedAccessProfileId
        )
      ]);
      setDrilldownSnapshot({
        citation,
        document,
        chunks
      });
      setDrilldownState("success");
    } catch (error) {
      const parsedError = parseApiError(error);
      setDrilldownState("error");
      setDrilldownError(parsedError.envelope);
      setDrilldownErrorMessage(parsedError.message);
    }
  }

  if (bootstrapState.isLoading) {
    return (
      <section className="page-stack" aria-live="polite">
        <PageHeader />
        <div className="state-panel">
          <p className="panel-title">Loading</p>
          <p>Loading backend bootstrap state before exposing the query surface.</p>
        </div>
      </section>
    );
  }

  if (bootstrapState.errorMessage) {
    return (
      <section className="page-stack" aria-live="polite">
        <PageHeader />
        <div className="state-panel state-panel-error">
          <p className="panel-title">Error</p>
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
        </div>
      </section>
    );
  }

  if (!isProductQueryEnabled) {
    return (
      <section className="page-stack">
        <PageHeader />
        <div className="state-panel">
          <p className="panel-title">Feature Flag Disabled</p>
          <p>
            <code>enable_product_query_ui</code> is currently disabled. The product
            query workflow stays hidden until the backend flag is enabled.
          </p>
        </div>
      </section>
    );
  }

  return (
    <section className="page-stack">
      <PageHeader />

      <section className="query-layout" aria-label="Product query workflow">
        <form className="query-form" onSubmit={handleSubmit}>
          <div className="form-row">
            <label htmlFor="access-profile">Access profile</label>
            <select
              disabled={isLoadingProfiles || accessProfiles.length === 0}
              id="access-profile"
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
            {selectedProfile ? (
              <p className="field-help">
                {selectedProfile.description} Source:{" "}
                {selectedProfile.source_systems.join(", ")}.
              </p>
            ) : null}
            {profileErrorMessage ? (
              <p className="inline-error">{profileErrorMessage}</p>
            ) : null}
          </div>

          <div className="form-row">
            <label htmlFor="question">Question</label>
            <textarea
              id="question"
              onChange={(event) => {
                setQuestion(event.target.value);
              }}
              placeholder="Ask about indexed policy, procedure, or product knowledge."
              rows={5}
              value={question}
            />
          </div>

          <fieldset className="segmented-field">
            <legend>Mode</legend>
            {(["auto", "deterministic", "agentic"] as QueryMode[]).map((item) => (
              <label key={item}>
                <input
                  checked={mode === item}
                  name="query-mode"
                  onChange={() => {
                    setMode(item);
                  }}
                  type="radio"
                  value={item}
                />
                <span>{item}</span>
              </label>
            ))}
          </fieldset>

          <div className="form-row compact-row">
            <label htmlFor="top-k">Evidence count</label>
            <input
              id="top-k"
              max={10}
              min={1}
              onChange={(event) => {
                setTopK(Number(event.target.value));
              }}
              type="number"
              value={topK}
            />
          </div>

          <button
            className="primary-button"
            disabled={queryState === "loading" || isLoadingProfiles}
            type="submit"
          >
            Submit query
          </button>
        </form>

        <div className="result-column" aria-live="polite">
          <QueryResultPanel
            onCitationSelect={handleCitationDrilldown}
            queryError={queryError}
            queryErrorMessage={queryErrorMessage}
            response={queryResponse}
            state={queryState}
          />
          <DocumentDrilldownPanel
            error={drilldownError}
            errorMessage={drilldownErrorMessage}
            snapshot={drilldownSnapshot}
            state={drilldownState}
          />
        </div>
      </section>
    </section>
  );
}

/**
 * Render the product query page header.
 *
 * @returns The heading and product surface context.
 */
function PageHeader(): ReactElement {
  return (
    <header className="page-header">
      <p className="eyebrow">Product Query</p>
      <h2>Ask the indexed knowledge base</h2>
      <p className="lede">
        Submit questions through the backend runtime and inspect grounded answers,
        route decisions, trace summaries, and evidence.
      </p>
    </header>
  );
}

interface QueryResultPanelProps {
  state: QueryViewState;
  response: QueryResponse | null;
  queryError: ErrorEnvelope | null;
  queryErrorMessage: string | null;
  onCitationSelect: (citation: Citation) => Promise<void>;
}

/**
 * Render query loading, success, no-evidence, and error states.
 *
 * @param props The query response state and citation action.
 * @returns The query result panel.
 */
function QueryResultPanel(props: QueryResultPanelProps): ReactElement {
  const { onCitationSelect, queryError, queryErrorMessage, response, state } = props;

  if (state === "loading") {
    return (
      <section className="state-panel">
        <p className="panel-title">Loading</p>
        <p>Running the query through the FastAPI backend.</p>
      </section>
    );
  }

  if (state === "error") {
    return (
      <section className="state-panel state-panel-error">
        <p className="panel-title">Error</p>
        <p>{queryErrorMessage ?? "The query request failed."}</p>
        {queryError ? <ErrorEnvelopeBlock envelope={queryError} /> : null}
      </section>
    );
  }

  if (state === "no-evidence") {
    return (
      <section className="state-panel state-panel-warning">
        <p className="panel-title">No Evidence</p>
        <p>{response?.answer ?? queryErrorMessage ?? "No grounded evidence was found."}</p>
        {queryError ? <ErrorEnvelopeBlock envelope={queryError} /> : null}
        {response?.trace_summary ? (
          <p className="trace-text">{response.trace_summary}</p>
        ) : null}
      </section>
    );
  }

  if (state === "success" && response) {
    return (
      <section className="answer-panel">
        <div className="answer-header">
          <p className="panel-title">Grounded Answer</p>
          <span className="count-pill">{response.citations.length} citations</span>
        </div>
        <p className="answer-text">{response.answer}</p>
        <dl className="answer-meta">
          <div>
            <dt>Route</dt>
            <dd>{response.route}</dd>
          </div>
          <div>
            <dt>Confidence</dt>
            <dd>{formatConfidence(response.confidence)}</dd>
          </div>
          <div>
            <dt>Trace</dt>
            <dd>{response.trace_summary ?? "Trace summary was not returned."}</dd>
          </div>
        </dl>
        <CitationList
          citations={response.citations}
          onCitationSelect={onCitationSelect}
        />
      </section>
    );
  }

  return (
    <section className="state-panel">
      <p className="panel-title">Ready</p>
      <p>Enter a question and submit it to see the grounded response state.</p>
    </section>
  );
}

interface CitationListProps {
  citations: Citation[];
  onCitationSelect: (citation: Citation) => Promise<void>;
}

/**
 * Render traceable citations with backend-backed drilldown actions.
 *
 * @param props Citation records and the drilldown callback.
 * @returns The citation list.
 */
function CitationList(props: CitationListProps): ReactElement {
  const { citations, onCitationSelect } = props;

  if (citations.length === 0) {
    return (
      <div className="citation-list-empty">
        <p>No citations were returned.</p>
      </div>
    );
  }

  return (
    <div className="citation-list">
      {citations.map((citation) => (
        <article className="citation-row" key={`${citation.document_id}:${citation.chunk_id}`}>
          <div>
            <p className="citation-title">{citation.title}</p>
            <p className="citation-meta">
              {citation.document_id} / {citation.chunk_id}
            </p>
            <p className="citation-meta">
              {citation.source_system} · {citation.section_path}
              {citation.page_or_sheet_ref ? ` · ${citation.page_or_sheet_ref}` : ""}
            </p>
            <p className="citation-meta">Retrieval score {formatScore(citation.score)}</p>
            {citation.evidence_snippet ? (
              <p className="snippet-text">{citation.evidence_snippet}</p>
            ) : null}
          </div>
          <button
            className="secondary-button compact-button"
            onClick={() => {
              void onCitationSelect(citation);
            }}
            type="button"
          >
            Open evidence
          </button>
        </article>
      ))}
    </div>
  );
}

interface DocumentDrilldownPanelProps {
  state: DrilldownViewState;
  snapshot: DocumentDrilldownSnapshot | null;
  error: ErrorEnvelope | null;
  errorMessage: string | null;
}

/**
 * Render document and chunk drilldown state for a selected citation.
 *
 * @param props The drilldown load state and backend document payload.
 * @returns The document drilldown panel.
 */
function DocumentDrilldownPanel(props: DocumentDrilldownPanelProps): ReactElement {
  const { error, errorMessage, snapshot, state } = props;

  if (state === "loading") {
    return (
      <section className="state-panel">
        <p className="panel-title">Loading Evidence</p>
        <p>Fetching document and chunk context from the backend APIs.</p>
      </section>
    );
  }

  if (state === "error") {
    return (
      <section className="state-panel state-panel-error">
        <p className="panel-title">Evidence Error</p>
        <p>{errorMessage ?? "The document drilldown request failed."}</p>
        {error ? <ErrorEnvelopeBlock envelope={error} /> : null}
      </section>
    );
  }

  if (state === "success" && snapshot) {
    const citedChunk = snapshot.chunks.find(
      (chunk) => chunk.chunk_id === snapshot.citation.chunk_id
    );

    return (
      <section className="document-panel">
        <div className="answer-header">
          <p className="panel-title">Document Drilldown</p>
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
            <dt>Cited chunk</dt>
            <dd>{snapshot.citation.chunk_id}</dd>
          </div>
        </dl>
        {citedChunk ? (
          <article className="chunk-detail">
            <p className="citation-title">{citedChunk.title}</p>
            <p className="citation-meta">
              {citedChunk.section_path}
              {citedChunk.page_or_sheet_ref ? ` · ${citedChunk.page_or_sheet_ref}` : ""}
            </p>
            <p className="citation-meta">
              {citedChunk.token_count} tokens · {citedChunk.content_hash}
            </p>
            <p className="snippet-text">{citedChunk.text_snippet}</p>
          </article>
        ) : null}
        <div className="chunk-list">
          {snapshot.chunks.map((chunk) => (
            <div className="chunk-row" key={chunk.chunk_id}>
              <span>{chunk.chunk_id}</span>
              <span>{chunk.section_path}</span>
              <span>{chunk.page_or_sheet_ref ?? "no page"}</span>
            </div>
          ))}
        </div>
      </section>
    );
  }

  return (
    <section className="state-panel">
      <p className="panel-title">Evidence</p>
      <p>Select a citation to load document and chunk context from the backend.</p>
    </section>
  );
}

interface ErrorEnvelopeBlockProps {
  envelope: ErrorEnvelope;
}

/**
 * Render a compact AI-friendly error envelope.
 *
 * @param props The error envelope to display.
 * @returns The formatted error envelope block.
 */
function ErrorEnvelopeBlock(props: ErrorEnvelopeBlockProps): ReactElement {
  const { envelope } = props;

  return (
    <dl className="error-envelope">
      <div>
        <dt>Code</dt>
        <dd>{envelope.error_code}</dd>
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
    </dl>
  );
}

/**
 * Determine whether a response is an explicit no-evidence refusal.
 *
 * @param response The query response returned by the backend.
 * @returns True when the response should render as no evidence.
 */
function isNoEvidenceResponse(response: QueryResponse): boolean {
  return response.errors.some(
    (error) => error.error_code === "retrieval.no_evidence"
  ) || (response.errors.length === 0 && response.citations.length === 0);
}

/**
 * Build a readable message from a backend error list.
 *
 * @param errors Backend error envelopes from a query response.
 * @returns A concise user-facing error message.
 */
function firstErrorMessage(errors: ErrorEnvelope[]): string | null {
  return errors[0]?.message ?? null;
}

/**
 * Format confidence as a stable percentage string.
 *
 * @param confidence The backend confidence score in the 0-1 range.
 * @returns The formatted percentage string.
 */
function formatConfidence(confidence: number): string {
  return `${Math.round(confidence * 100)}%`;
}

/**
 * Format retrieval score values without implying score semantics.
 *
 * @param score The backend retrieval score for one citation.
 * @returns The formatted retrieval score.
 */
function formatScore(score: number): string {
  return score.toFixed(3);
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
