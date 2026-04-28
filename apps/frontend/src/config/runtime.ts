/**
 * Shared runtime configuration for the local frontend shell.
 */
export interface FrontendRuntimeConfig {
  apiBaseUrl: string;
}

/**
 * Normalize the configured backend base URL.
 *
 * @param rawValue The raw environment variable value.
 * @returns A normalized absolute base URL without a trailing slash.
 */
function resolveApiBaseUrl(rawValue: string | undefined): string {
  const fallbackBaseUrl = "http://127.0.0.1:8000";
  const candidate = (rawValue ?? fallbackBaseUrl).trim();
  return candidate.replace(/\/+$/, "");
}

export const frontendRuntimeConfig: FrontendRuntimeConfig = {
  apiBaseUrl: resolveApiBaseUrl(import.meta.env.VITE_API_BASE_URL)
};
