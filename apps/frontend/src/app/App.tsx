import type { ReactElement } from "react";
import { BrowserRouter } from "react-router-dom";

import { AppRoutes } from "./AppRoutes";
import { useAppBootstrap } from "./useBootstrap";

/**
 * Root React application for the frontend shell.
 *
 * @returns The mounted browser-routed SPA.
 */
export function App(): ReactElement {
  const bootstrapState = useAppBootstrap();

  return (
    <BrowserRouter>
      <AppRoutes bootstrapState={bootstrapState} />
    </BrowserRouter>
  );
}
