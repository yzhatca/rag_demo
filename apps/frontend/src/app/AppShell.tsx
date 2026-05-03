import type { ReactElement } from "react";
import { NavLink, Outlet } from "react-router-dom";

import { frontendRuntimeConfig } from "../config/runtime";
import type { BootstrapLoadState } from "./useBootstrap";

/**
 * Shared shell layout for product and operator routes.
 */
export interface AppShellProps {
  bootstrapState: BootstrapLoadState;
}

/**
 * Render the shared SPA chrome and status rail.
 *
 * @param props The current bootstrap state used by the shell.
 * @returns The shared app shell.
 */
export function AppShell(props: AppShellProps): ReactElement {
  const { bootstrapState } = props;
  const healthStatus = bootstrapState.snapshot?.health.status ?? "loading";
  const isOperatorConsoleEnabled =
    bootstrapState.snapshot?.isOperatorConsoleUiEnabled ?? false;

  return (
    <div className="app-shell">
      <aside className="shell-sidebar">
        <div className="brand-lockup">
          <p className="eyebrow">Knowledge Base Harness</p>
          <h1>Frontend Integration Shell</h1>
          <p className="lede">
            A React SPA baseline for future product query and operator pages.
          </p>
        </div>

        <nav className="shell-nav" aria-label="Primary">
          <NavLink
            className={({ isActive }) => (isActive ? "nav-link nav-link-active" : "nav-link")}
            to="/product"
          >
            Product Surface
          </NavLink>
          {isOperatorConsoleEnabled ? (
            <NavLink
              className={({ isActive }) =>
                isActive ? "nav-link nav-link-active" : "nav-link"
              }
              to="/operator"
            >
              Operator Surface
            </NavLink>
          ) : null}
        </nav>

        <div className="status-card">
          <p className="status-label">Backend Base URL</p>
          <code>{frontendRuntimeConfig.apiBaseUrl}</code>
          <p className="status-label">Health</p>
          <span className={`health-pill health-pill-${healthStatus}`}>{healthStatus}</span>
        </div>
      </aside>

      <main className="shell-content">
        <Outlet />
      </main>
    </div>
  );
}
