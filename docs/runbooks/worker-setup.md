# Worker Setup Runbook

## Purpose

This runbook explains how to connect the harness planner, generator, and evaluator to external command-line workers.

The recommended local path is:

1. sign in interactively to the worker CLI you want to use
2. run `python scripts/configure_workers.py`
3. inspect the probe output
4. rerun with `--smoke-test` to verify headless access
5. write `harness/worker-config.json` when the desired backend is ready

## Supported Command Input Modes

The harness supports these command input modes:

- `stdin-json`: send the full worker payload to standard input as JSON
- `stdin-prompt`: send a rendered prompt to standard input
- `prompt-arg`: append the rendered prompt as the final command argument
- `json-file-arg`: write a temporary JSON file and pass its path as the final argument
- `prompt-file-arg`: write a temporary prompt file and pass its path as the final argument

The harness supports these output modes:

- `json`: expect stdout to be pure JSON
- `json-in-text`: extract the first JSON object or array from wrapped stdout
- `text`: keep stdout as raw text inside the worker report

## Configuration Sources

The harness resolves worker command configuration in this order:

1. explicit CLI argument such as `--planner-command`
2. `harness/worker-config.json`
3. environment variables such as `HARNESS_PLANNER_COMMAND`

The harness CLI scripts now load `.env` and `.env.local` automatically before resolving worker commands,
but personal Gemini or ChatGPT subscription auth should not be stored there.

Role-specific model selection is controlled through the worker command itself.
For example:

- planner: `python scripts/codex_wsl_worker.py --model gpt-5.5 --reasoning-effort xhigh`
- generator: `python scripts/codex_wsl_worker.py --model gpt-5.5 --unsafe-write --reasoning-effort high`

If `gpt-5.5` fails with a model-version compatibility error, upgrade the WSL Codex CLI from inside the WSL/NVM Node environment:

```powershell
wsl.exe -- bash -lc 'source "$HOME/.nvm/nvm.sh" && nvm use default && npm install -g @openai/codex@latest && codex --version'
```
- evaluator: `npx.cmd -y @google/gemini-cli --model gemini-3.1-pro-preview --output-format json --prompt " "`

As of `2026-04-22`, Gemini CLI documentation describes the advanced Gemini 3.1 line as `gemini-3.1-pro-preview`, not a stable `gemini-3.1-pro` identifier.

For explicit CLI commands, you can now also override input and output parsing:

- `--planner-input-mode`
- `--planner-output-mode`
- `--generator-input-mode`
- `--generator-output-mode`
- `--evaluator-input-mode`
- `--evaluator-output-mode`

## Backend Detection Script

Use the local detection script to inspect backend availability:

```powershell
python scripts/configure_workers.py
```

This prints:

- detected backend availability
- whether authentication is configured
- whether each backend is fully ready
- recommended worker assignments when a backend is ready

When you generate a config from this script, each worker entry now includes a `backend_id`.
That lets the runtime preflight check confirm whether the configured workers are actually runnable
before a story loop begins.

To run lightweight smoke tests for authenticated backends:

```powershell
python scripts/configure_workers.py --smoke-test
```

## Gemini CLI Example

The official Gemini CLI supports headless mode with `--prompt` and JSON output with `--output-format json`.

On this Windows host, the most reliable entrypoint is currently `npx.cmd`, not `npx.ps1`, because the PowerShell execution policy blocks the `.ps1` wrapper.

Detected local behavior on this machine:

- `npx.cmd -y @google/gemini-cli --help` works
- headless JSON mode can be invoked as a process
- the preferred local auth model is Google-account sign-in, not a repository API key

Recommended OAuth/session flow:

```powershell
npx.cmd -y @google/gemini-cli
```

Then choose `Sign in with Google`, complete the browser flow, and verify readiness with:

```powershell
python scripts/configure_workers.py --smoke-test
```

On this machine, Gemini CLI `0.38.2` expects the selected auth mode in
`%USERPROFILE%\.gemini\settings.json` under `security.auth.selectedType`.
For Google-account OAuth, the current value is:

```json
{
  "security": {
    "auth": {
      "selectedType": "oauth-personal"
    }
  }
}
```

That setting only selects the auth method. Headless automation still needs one successful
interactive browser login so Gemini CLI can cache reusable OAuth credentials locally.
If `--smoke-test` only prints `Opening authentication page in your browser...`, the backend
is not ready yet and should not be treated as a passing evaluator worker.

Because evaluator prompts can grow large on Windows, the harness now sends Gemini prompt content through
`stdin` while keeping a minimal `--prompt " "` placeholder in the command itself. This avoids the Windows
command-line length limit during evaluator review.

Example config:

```json
{
  "workers": {
    "planner": {
      "enabled": true,
      "input_mode": "stdin-prompt",
      "output_mode": "json-in-text",
      "command": ["npx.cmd", "-y", "@google/gemini-cli", "--output-format", "json", "--prompt", " "]
    }
  }
}
```

Preferred setup flow:

```powershell
python scripts/configure_workers.py --smoke-test --use-recommended --write-config
```

After the config is written, run stories through the preflight-aware entrypoint:

```powershell
python scripts/run_configured_story.py --story-id S005 --force
```

If you only want to check readiness and exit without starting planner or generator work, use:

```powershell
python scripts/run_configured_story.py --story-id S005 --preflight-only
```

If you need to rerun quality gates after a harness code change without retriggering planner or generator work, use:

```powershell
python scripts/run_configured_story.py --story-id S008 --quality-gates-only
```

To rerun only a subset of quality gates and still persist a fresh `quality-gates` report plus `loop-state` history entry, use:

```powershell
python scripts/run_configured_story.py --story-id S008 --quality-gates-only --gate "eval tests" --gate "schema tests"
```

The preflight now checks only the workers required for the selected story:

- stories without evaluator review require `planner + generator`
- stories that set `requires_evaluator=true` require `planner + generator + evaluator`

If the configured backend is blocked, the script returns an AI-friendly error envelope instead of
failing later inside the worker process.

During a real story run, the CLI now prints live harness progress lines to the console on `stderr`
for steps such as planner start, generator start, quality gates, evaluator review, and final status.
The final machine-readable story state still prints to `stdout`.

## Codex CLI Notes

Codex is intended to use ChatGPT-account sign-in rather than a repository-managed API key. On this machine,
the Windows Store-packaged executable currently returns an access error when invoked directly from this workspace.
Because of that, the harness does not ship with a verified Codex command preset yet.

What this means in practice:

- the local `~/.codex/auth.json` file shows that the account sign-in likely succeeded
- the failure happens earlier, at process launch time
- PowerShell resolves `codex.exe` to the Windows Store package directory under `Program Files\WindowsApps`
- that packaged binary is not reliably callable for harness automation on this host, so the shell returns `Access is denied`

Recommended path for Codex integration:

1. Use `WSL2` as the primary Codex CLI environment on Windows rather than relying on the Windows Store package path
2. In WSL, install Node.js first, then install Codex CLI:

```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/master/install.sh | bash
nvm install 22
npm i -g @openai/codex
codex --login
```

3. Verify the WSL install works before wiring it into the harness:

```bash
codex --help
```

4. If WSL still resolves `codex` or `npm` to `/mnt/c/...`, you are still hitting the Windows shim path. In that case, use the repository wrapper from Windows:

```powershell
python scripts/run_codex_wsl.py -- --help
python scripts/run_codex_wsl.py -- login status
python scripts/codex_wsl_worker.py --probe
```

This wrapper enters WSL, sources `~/.nvm/nvm.sh`, prepends the Linux Node install under `~/.nvm/versions/node/*/bin`, changes into the target workspace, and then runs `codex`.

For harness command mode, the repository also includes a dedicated worker wrapper:

```powershell
python scripts/codex_wsl_worker.py "Return exactly this JSON object and nothing else: {\"status\":\"ok\"}"
```

When the generator needs to modify repository files from a Windows-hosted workspace mounted into WSL, use `--unsafe-write` so Codex bypasses its own sandbox layer. This is the recommended local setting for the generator role in this repository because the normal WSL sandbox path can see the mounted workspace as read-only.

If that prints a JSON object successfully, `python scripts/configure_workers.py --smoke-test` can now mark `codex-wsl` as a ready backend and write it into `harness/worker-config.json`.

5. After a callable WSL command exists, revisit harness integration with a dedicated backend preset or an explicit command wrapper
6. If you do not plan to use Codex immediately, remove or ignore the Windows Store `codex.exe` path for harness automation so backend probes do not suggest a broken local path

Official note: the current OpenAI Codex CLI docs state that Windows support is experimental and recommend WSL2 for the best Windows experience.

## Mock Worker Example

You can test command mode today with the included mock worker:

```powershell
python scripts/run_orchestrator.py `
  --story-id S004 `
  --planner-command "python scripts/mock_ai_worker.py --role planner --input-mode stdin-json" `
  --generator-command "python scripts/mock_ai_worker.py --role generator --input-mode stdin-json" `
  --evaluator-command "python scripts/mock_ai_worker.py --role evaluator --input-mode stdin-json" `
  --force
```

You can also test wrapped JSON output:

```powershell
python scripts/run_planner.py `
  --story-id S003 `
  --command "python scripts/mock_ai_worker.py --role planner --input-mode prompt-arg --wrap-json markdown" `
  --input-mode prompt-arg `
  --output-mode json-in-text
```

## Review Flow

When an evaluator returns `FAIL`, the story enters `awaiting_human_review`.

Resume options:

- approve repair round:
  - `python scripts/run_orchestrator.py --story-id S007 --review-decision approve --review-notes "Apply the approved fixes and rerun checks."`
- reject the story:
  - `python scripts/run_orchestrator.py --story-id S007 --review-decision reject`

The resulting reports and current state are written to `tasks/reports/`.

The harness now persists a dedicated `human-review` report and records review history inside `loop-state.json`.
