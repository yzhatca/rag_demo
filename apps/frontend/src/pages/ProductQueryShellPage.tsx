import type { ReactElement } from "react";
import type { BootstrapLoadState } from "../app/useBootstrap";

/**
 * Product query shell page props.
 */
export interface ProductQueryShellPageProps {
  bootstrapState: BootstrapLoadState;
}

/**
 * Render the feature-flagged product query shell.
 *
 * @param props The backend bootstrap state for the page.
 * @returns The product query shell page.
 */
export function ProductQueryShellPage(
  props: ProductQueryShellPageProps
): ReactElement {
  const { bootstrapState } = props;
  const featureFlags = bootstrapState.snapshot?.featureFlags ?? [];
  const productFlag = featureFlags.find(
    (flag) => flag.flag_key === "enable_product_query_ui"
  );

  return (
    <section className="page-stack">
      <header className="hero-card">
        <p className="eyebrow">Product UI</p>
        <h2>Query shell and integration baseline</h2>
        <p className="lede">
          This route is the foundation for the future grounded query flow. It
          already reads backend health and feature flags through the typed API
          client and stays dark by default.
        </p>
        <div className="hero-actions">
          <button
            className="secondary-button"
            onClick={() => {
              void bootstrapState.reload();
            }}
            type="button"
          >
            Reload backend state
          </button>
        </div>
      </header>

      <div className="panel-grid">
        <article className="panel-card">
          <p className="panel-title">Shell status</p>
          {bootstrapState.isLoading ? <p>Loading backend bootstrap data.</p> : null}
          {!bootstrapState.isLoading && bootstrapState.errorMessage ? (
            <p>{bootstrapState.errorMessage}</p>
          ) : null}
          {!bootstrapState.isLoading &&
          !bootstrapState.errorMessage &&
          !bootstrapState.snapshot?.isProductQueryUiEnabled ? (
            <div className="flag-callout">
              <p className="panel-title">Feature flag disabled</p>
              <p>
                <code>enable_product_query_ui</code> is default-off. Enable it
                through the backend feature-flag API before exposing the product
                shell locally.
              </p>
              {productFlag ? (
                <p>
                  Owner: <strong>{productFlag.owner}</strong>
                </p>
              ) : null}
            </div>
          ) : null}
          {!bootstrapState.isLoading &&
          !bootstrapState.errorMessage &&
          bootstrapState.snapshot?.isProductQueryUiEnabled ? (
            <div className="success-callout">
              <p className="panel-title">Feature flag enabled</p>
              <p>
                The shared React shell is live and ready for the grounded query
                workflow planned in <code>S013</code>.
              </p>
            </div>
          ) : null}
        </article>

        <article className="panel-card">
          <p className="panel-title">Local connectivity</p>
          <p>
            Service: <strong>{bootstrapState.snapshot?.health.service ?? "pending"}</strong>
          </p>
          <p>
            Environment:{" "}
            <strong>{bootstrapState.snapshot?.health.environment ?? "pending"}</strong>
          </p>
          <p>
            Providers reported:{" "}
            <strong>{bootstrapState.snapshot?.health.providers.length ?? 0}</strong>
          </p>
        </article>

        <article className="panel-card">
          <p className="panel-title">Next implementation targets</p>
          <ul className="plain-list">
            <li>Wire the product query form to `POST /queries`.</li>
            <li>Render grounded answers, citations, and trace summaries.</li>
            <li>Expand the operator route into ingestion and eval pages.</li>
          </ul>
        </article>
      </div>
    </section>
  );
}
