# Local Development Runbook

## Recommended Environment

- Windows host
- WSL Ubuntu 22.04
- Docker running inside WSL
- Postgres + pgvector inside Docker

## Bootstrap Steps

1. Copy `.env.example` to `.env`
2. Start the database in WSL:
   - `docker compose -f infra/docker/compose.yml up -d`
3. Install Python dependencies:
   - `python -m pip install -e .[dev]`
4. Sign in to Gemini locally if you want to use it for the harness:
   - `npx.cmd -y @google/gemini-cli`
   - choose `Sign in with Google`
5. If you want to use Codex on Windows, prefer a WSL install instead of the Windows Store package path:
   - `wsl`
   - install Node.js in WSL
   - `npm i -g @openai/codex`
   - `codex --login`
   - from Windows, verify the WSL install with `python scripts/run_codex_wsl.py -- login status`
6. Detect worker backends:
   - `python scripts/configure_workers.py`
7. Verify headless access:
   - `python scripts/configure_workers.py --smoke-test`
8. Write the local worker config when the backend is ready:
   - `python scripts/configure_workers.py --smoke-test --use-recommended --write-config`
9. Run a story with configured workers:
   - `python scripts/run_configured_story.py --story-id S005 --force`
   - if you only want a readiness check, use `python scripts/run_configured_story.py --story-id S005 --preflight-only`
   - if you only want to refresh persisted quality-gate results without rerunning planner or generator, use `python scripts/run_configured_story.py --story-id S008 --quality-gates-only`
   - to refresh only specific gates and still persist a new harness record, use `python scripts/run_configured_story.py --story-id S008 --quality-gates-only --gate "eval tests" --gate "schema tests"`
   - live phase progress is printed to the console on `stderr` while the final JSON result is printed on `stdout`
10. Run the repository quality gate:
   - `python scripts/quality_gate.py`
11. Start the API:
   - `uvicorn apps.backend.app.main:app --reload --host 0.0.0.0 --port 8000`
12. Start the React SPA shell:
   - `cd apps/frontend`
   - `npm install`
   - `npm run dev`

## Notes

- The first frontend version is only a thin debugging and operations console.
- If `langgraph` is missing, graph builder functions should raise a clear installation message.
- Secrets must stay in the local `.env` file and never be committed.
- The harness CLI scripts now load `.env` and `.env.local` automatically.
- The frontend Vite app reads `VITE_*` variables from the repository root `.env` file so `VITE_API_BASE_URL` stays aligned with the backend runtime.
- Personal Gemini or ChatGPT subscription auth should stay in local CLI session state, not in `.env`.
- If `codex --help` resolves to a Windows Store package under `Program Files\\WindowsApps` and returns `Access is denied`, treat that as a local launch-path problem rather than an account-auth problem. The preferred fix is a separate WSL Codex CLI install.
- If WSL still resolves `codex` to `/mnt/c/.../AppData/Roaming/npm/codex`, the shell is still inheriting Windows npm shims ahead of the Linux install. Use `python scripts/run_codex_wsl.py` to force a Linux-first bootstrap path.
