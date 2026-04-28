# Frontend Shell

`S012` establishes the first formal frontend delivery as a `React + TypeScript + Vite` SPA.

## Local Development

1. Copy the repository `.env.example` to `.env`
2. Start the FastAPI backend on `http://127.0.0.1:8000`
3. Install frontend dependencies:
   - `cd apps/frontend`
   - `npm install`
4. Start the SPA:
   - `npm run dev`

The Vite runtime reads `VITE_*` variables from the repository root `.env` file through `envDir`, so the frontend and backend share the same local API base URL and allowed-origin settings.

## Delivered In `S012`

- shared app shell and navigation for product and operator routes
- typed backend API client for `/health`, `/feature-flags`, and future `/queries`
- product query shell gated by `enable_product_query_ui` by default
- backend connectivity status wired into the shell for local integration smoke testing
