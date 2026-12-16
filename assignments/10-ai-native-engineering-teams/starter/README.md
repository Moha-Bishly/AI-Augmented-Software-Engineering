# Starter — LLM Gateway, Task-Aware Routing & Fallback

Two LLM tasks of different difficulty — **easy** (`classify_sentiment`) and **hard** (`explain_bug`) — routed through a single **LiteLLM** gateway choke point (`call_model_with_metrics` / `call_model`) with guarded fallback and per-request latency/cost telemetry.

## Default Routing Config
- `EASY_MODEL`: `ollama/llama3.1:8b` (local Ollama, `$0/token`)
- `HARD_MODEL`: `gemini/gemini-3.5-flash-lite` (hosted Google AI Studio)
- `FALLBACK_MODEL`: `ollama/llama3.1:8b` (local fallback on primary error/timeout, with loop guard)

All model IDs and timeouts can be overridden via environment variables or a local `.env` file (never committed).

## Setup
```bash
python -m venv .venv
# Activate venv, or invoke .venv/Scripts/python.exe directly on Windows
python -m pip install -r requirements.txt

# Copy the template and add your key (NEVER commit .env)
cp .env.example .env
# Edit .env and set GEMINI_API_KEY=...
```

Make sure Ollama is running locally with `llama3.1:8b` pulled:
```bash
ollama pull llama3.1:8b
ollama serve
```

## Usage
Run the two-task smoke test:
```bash
python gateway_app.py
```

Run the unit tests (mocked LiteLLM — verifies routing, error/timeout fallback, loop guards, and cost math):
```bash
python -m unittest test_gateway.py -v
```

Run the full 20-request benchmark (10 easy routed + 10 hard routed + 10 strong-only baseline + live fallback check):
```bash
python benchmark.py
```

## Files
- `gateway_app.py` — LiteLLM gateway choke point, task-aware routing, loop-guarded fallback, and cost/latency telemetry
- `benchmark.py` — 20-request benchmark + always-strong baseline + live fallback verification
- `results.json` — recorded benchmark metrics and outputs used in `../writeup.md`
- `test_gateway.py` — unit test suite (8 tests)
- `.env.example` — environment variable template (no real secrets)
- `requirements.txt` — Python dependencies (`litellm`)
