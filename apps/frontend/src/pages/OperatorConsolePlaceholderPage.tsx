import type { ReactElement } from "react";

/**
 * Render the reserved operator console placeholder page.
 *
 * @returns The operator placeholder route.
 */
export function OperatorConsolePlaceholderPage(): ReactElement {
  return (
    <section className="page-stack">
      <header className="hero-card">
        <p className="eyebrow">Operator UI</p>
        <h2>Route reserved for Phase 6 surfaces</h2>
        <p className="lede">
          Shared routing already exists for ingestion, eval, and feature-flag
          pages, but the operator console itself remains out of scope for
          <code>S012</code>.
        </p>
      </header>
    </section>
  );
}
