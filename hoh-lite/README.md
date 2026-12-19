# HoH-lite

HoH-lite is a lightweight, extensible implementation of the core
[Harness-of-Harness](https://arxiv.org/abs/2609.01481) workflow. It runs the
Planner–Developer–Tester loop and carries the project forward between
iterations. You can add harnesses and adapters for other benchmarks or real
projects.

## Quick start

You need Python 3.12+, Godot 4, and the CLI and credentials for your chosen
harness. The bundled example also needs an external benchmark checkout,
Node.js/npm, bubblewrap, Xvfb, xdotool, and FFmpeg for MCP and replay.

From `hoh-lite/`:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e /path/to/benchmark -e '.[gamecraft-bench]'
cp .env.example .env
# Set GAMELOOP_HOME, GAMELOOP_BENCH, and your local credentials in .env.
gameloop-godot-mcp-vendor prepare
gameloop --config configs/harnesses/codex-gpt-5.5.json \
  --bench /path/to/benchmark \
  --task tasks/your-task \
  --run-id my-run
```

Run IDs must be new. To continue from an archived trial, use a new run ID with
`--seed-trial-dir` and `--start-loop-index`; reusing an existing run ID fails
before its receipts or artifacts can be overwritten.

To pick the latest completed valid loop from a previous run automatically, use
`--resume-from runs/old-run --run-id new-run` with the same `--task`. Partial
work in an interrupted loop is left untouched in the old run.

Each run writes `reproducibility.json` with the observed tool versions, source
and benchmark revisions, role bindings, and configuration hash. The paper used
Codex CLI 0.142.5; the default profile accepts the installed Codex CLI, so
check this manifest before comparing a run with the paper's results.

Choose another profile in `configs/harnesses/` to use a different harness or
model. For a new benchmark or real project, add an adapter to the registry.

## Pi with DeepSeek, Kimi, or MiniMax

The `pi` harness supports three provider routes:

| Route | Models | Credentials |
| :--- | :--- | :--- |
| `pjlab` | `minimax-m3` | `PJLAB_API_KEY` / `PJLAB_API_KEY_FILE`, optional `PJLAB_BASE_URL` |
| `deepseek` | `deepseek-v4-flash`, `deepseek-v4-pro`, or any model ID | `DEEPSEEK_API_KEY` / `DEEPSEEK_API_KEY_FILE`, optional `DEEPSEEK_BASE_URL` |
| `kimi` | `kimi-k3`, `kimi-k3.1-pro`, `kimi-for-coding`, or any model ID | `KIMI_API_KEY` (or `MOONSHOT_API_KEY`) and optional `KIMI_BASE_URL` / `MOONSHOT_BASE_URL` |

Install Pi (the adapter and doctor accept the pinned `0.80.10` release and the
managed `1.10.0` release):

```bash
# Managed installer (currently installs 1.10.0)
curl -fsSL https://pi.dev/install.sh | sh
# Or the pinned npm release used by the original paper profile
npm install -g @mariozechner/pi-coding-agent@0.80.10
pi --version
```

The provider is inferred from the model ID or can be forced with
`GAMELOOP_PI_PROVIDER=pjlab|deepseek|kimi`. Put the credentials in `.env`:

```env
DEEPSEEK_API_KEY=...
KIMI_API_KEY=...
# Optional endpoint overrides, for example:
# DEEPSEEK_BASE_URL=https://api.deepseek.com
# KIMI_BASE_URL=https://api.kimi.com/coding/v1
```

Run with one of the bundled configs:

```bash
gameloop --config configs/harnesses/pi-deepseek-v4-flash.json \
  --bench /path/to/gamecraft-bench --task tasks/<task-slug> \
  --run-id pi-deepseek-1 --no-codex-login

gameloop --config configs/harnesses/pi-kimi-k3.json \
  --bench /path/to/gamecraft-bench --task tasks/<task-slug> \
  --run-id pi-kimi-1 --no-codex-login

gameloop --config configs/harnesses/pi-deepseek-kimi.json \
  --bench /path/to/gamecraft-bench --task tasks/<task-slug> \
  --run-id pi-mixed-1 --no-codex-login
```

The Pi adapter exposes only the `read`, `bash`, `edit`, and `write` tools, so
its configs disable `godot_mcp`. The mixed config uses DeepSeek for the planner
and Kimi for development and testing; these bundled configs omit
`experiment_id` so roles can use different models. If you do not have a Codex
login, pass `--no-codex-login` and configure a vision-capable verifier judge,
for example `GAMECRAFT_BENCH_JUDGE=kimi` (see `.env.example`).

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) ·
[Apache-2.0 License](LICENSE)
