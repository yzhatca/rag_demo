import type { ReactElement } from "react";
import { Link } from "react-router-dom";

/**
 * Render the SPA fallback route.
 *
 * @returns The not-found page.
 */
export function NotFoundPage(): ReactElement {
  return (
    <section className="page-stack">
      <header className="hero-card">
        <p className="eyebrow">Missing Route</p>
        <h2>The requested frontend route does not exist.</h2>
        <p className="lede">
          Return to the product shell to continue local integration work.
        </p>
        <Link className="primary-link" to="/product">
          Go to product shell
        </Link>
      </header>
    </section>
  );
}
