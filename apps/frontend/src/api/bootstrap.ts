import type { FeatureFlag, HealthResponse } from "./contracts";
import { backendApiClient, type BackendApiClient } from "./client";

/**
 * Aggregated bootstrap payload used by the app shell.
 */
export interface AppBootstrapSnapshot {
  health: HealthResponse;
  featureFlags: FeatureFlag[];
  isProductQueryUiEnabled: boolean;
  isOperatorConsoleUiEnabled: boolean;
}

/**
 * Load the backend data required to bootstrap the SPA shell.
 *
 * @param client The typed backend API client.
 * @returns The aggregated backend snapshot for the shell.
 */
export async function loadAppBootstrap(
  client: BackendApiClient = backendApiClient
): Promise<AppBootstrapSnapshot> {
  const [health, featureFlagList] = await Promise.all([
    client.getHealth(),
    client.listFeatureFlags()
  ]);
  return {
    health,
    featureFlags: featureFlagList.flags,
    isProductQueryUiEnabled: featureFlagList.flags.some(
      (flag) => flag.flag_key === "enable_product_query_ui" && flag.current_enabled
    ),
    isOperatorConsoleUiEnabled: featureFlagList.flags.some(
      (flag) => flag.flag_key === "enable_operator_console_ui" && flag.current_enabled
    )
  };
}
