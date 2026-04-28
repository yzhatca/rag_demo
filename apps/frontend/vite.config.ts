import { fileURLToPath } from "node:url";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

/**
 * Return the repository root so Vite can read the shared local `.env` file.
 *
 * @returns The absolute repository root path.
 */
function getRepositoryRoot(): string {
  return fileURLToPath(new URL("../..", import.meta.url));
}

export default defineConfig({
  plugins: [react()],
  envDir: getRepositoryRoot(),
  server: {
    host: "0.0.0.0",
    port: 5173,
    strictPort: true
  },
  preview: {
    host: "0.0.0.0",
    port: 4173,
    strictPort: true
  }
});
