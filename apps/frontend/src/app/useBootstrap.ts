import { startTransition, useEffect, useEffectEvent, useState } from "react";

import { ApiClientError } from "../api/client";
import {
  loadAppBootstrap,
  type AppBootstrapSnapshot
} from "../api/bootstrap";

/**
 * UI load state for the initial app bootstrap fetch.
 */
export interface BootstrapLoadState {
  isLoading: boolean;
  errorMessage: string | null;
  snapshot: AppBootstrapSnapshot | null;
  reload: () => Promise<void>;
}

/**
 * Load backend bootstrap data for the SPA shell.
 *
 * @returns The current bootstrap load state plus a reload action.
 */
export function useAppBootstrap(): BootstrapLoadState {
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [snapshot, setSnapshot] = useState<AppBootstrapSnapshot | null>(null);

  /**
   * Fetch and store the current backend bootstrap payload.
   */
  const loadBootstrap = useEffectEvent(async (): Promise<void> => {
    setIsLoading(true);
    try {
      const nextSnapshot = await loadAppBootstrap();
      startTransition(() => {
        setSnapshot(nextSnapshot);
      });
      setErrorMessage(null);
    } catch (error) {
      const message =
        error instanceof ApiClientError
          ? `${error.message} Status ${error.status}.`
          : "Unable to reach the backend API.";
      setErrorMessage(message);
    } finally {
      setIsLoading(false);
    }
  });

  useEffect(() => {
    void loadBootstrap();
  }, [loadBootstrap]);

  return {
    isLoading,
    errorMessage,
    snapshot,
    reload: loadBootstrap
  };
}
