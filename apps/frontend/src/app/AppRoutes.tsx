import type { ReactElement } from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import { AppShell } from "./AppShell";
import type { BootstrapLoadState } from "./useBootstrap";
import { NotFoundPage } from "../pages/NotFoundPage";
import { OperatorConsolePage } from "../pages/OperatorConsolePage";
import { ProductQueryShellPage } from "../pages/ProductQueryShellPage";

/**
 * Route configuration for the shared SPA shell.
 */
export interface AppRoutesProps {
  bootstrapState: BootstrapLoadState;
}

/**
 * Render the shared frontend route tree.
 *
 * @param props The bootstrap state required by top-level pages.
 * @returns The route tree for the SPA shell.
 */
export function AppRoutes(props: AppRoutesProps): ReactElement {
  const { bootstrapState } = props;

  return (
    <Routes>
      <Route element={<AppShell bootstrapState={bootstrapState} />}>
        <Route index element={<Navigate replace to="/product" />} />
        <Route
          path="/product"
          element={<ProductQueryShellPage bootstrapState={bootstrapState} />}
        />
        <Route
          path="/operator"
          element={<OperatorConsolePage bootstrapState={bootstrapState} />}
        />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
