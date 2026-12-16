# Week 10 Writeup — AI-Native Teams: Gateway, Routing & Cost

## 1. Routing & Fallback Configuration

All model calls in [starter/gateway_app.py](starter/gateway_app.py) flow through a single **LiteLLM** gateway choke point (`call_model_with_metrics` / `call_model`). Secrets (`GEMINI_API_KEY`) are loaded strictly from environment variables (or a git-ignored local `.env` file documented in [starter/.env.example](starter/.env.example)) and are **never committed**.

| Setting | Default Model | Provider / Deployment | Pricing (Input / Output per 1M tokens) | Role |
| :--- | :--- | :--- | :--- | :--- |
| `EASY_MODEL` | `ollama/llama3.1:8b` | Local Ollama (`http://localhost:11434`) | `$0.00 / $0.00` | Low-complexity classification (`classify_sentiment`) |
| `HARD_MODEL` | `gemini/gemini-3.5-flash-lite` | Google AI Studio (Hosted via LiteLLM) | `$0.30 / $2.50` | High-complexity reasoning (`explain_bug`) |
| `FALLBACK_MODEL` | `ollama/llama3.1:8b` | Local Ollama (`http://localhost:11434`) | `$0.00 / $0.00` | Availability fallback on primary error/timeout |
| `REQUEST_TIMEOUT` | `60s` | Per-call timeout | — | Prevents hanging requests before triggering fallback |

### Routing & Fallback Rules
1. **Task-aware routing (`select_model` / `route`)**:
   - `task == "easy"` (`classify_sentiment`) → `EASY_MODEL` (`ollama/llama3.1:8b`).
   - `task == "hard"` (`explain_bug`) → `HARD_MODEL` (`gemini/gemini-3.5-flash-lite`).
   - Unknown task labels raise `ValueError` immediately rather than silently defaulting.
2. **Loop-guarded fallback (`call_model_with_metrics`)**:
   - Any primary exception (HTTP 4xx/5xx, rate limit, connection error, or `timeout=60s` expiration) is caught and logged.
   - Fallback triggers **only** when `_allow_fallback=True` **and** `model != FALLBACK_MODEL`.
   - The fallback call passes `_allow_fallback=False`, guaranteeing at most 1 retry and eliminating infinite recursion loops.
   - Verified both by unit tests ([starter/test_gateway.py](starter/test_gateway.py), **8/8 passing**) and **live execution**:
     - During the benchmark itself, `H06` hit a genuine Google API **HTTP 503 (`ServiceUnavailableError`)** due to high demand; the gateway automatically fell back to `ollama/llama3.1:8b` (`7.46s`, `$0.000000`).
     - In an explicit live fallback test (`gemini/non-existent-model-for-fallback-test` → **HTTP 404 `NotFoundError`**), the gateway fell back cleanly to `ollama/llama3.1:8b` in `2.54s` and returned `"Positive"`.

---

## 2. Benchmark Results (20 Routed Runs + Strong-Only Baseline)

Generated via `python benchmark.py` (full raw telemetry saved in [starter/results.json](starter/results.json), timestamp `2026-12-16T18:33:25Z`). Local Ollama calls are `$0.00`; hosted Gemini costs use LiteLLM's published standard paid-tier rates (`$0.30/1M` input, `$2.50/1M` output).

### Route Summary (Per-Route Averages & Medians)

| Route | Model Used | Runs | Avg Latency | Median Latency | Total Tokens (In / Out) | Avg Cost / Req | Total Cost | Fallbacks |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Easy (routed)** | `ollama/llama3.1:8b` | 10 | `1.086s`* | **`0.076s`** | `392` (`367 / 25`) | **`$0.000000`** | **`$0.000000`** | `0` |
| **Hard (routed)** | `gemini/gemini-3.5-flash-lite` (+1 fallback) | 10 | `2.218s` | **`1.088s`** | `1,973` (`608 / 1,365`) | `$0.000333` (`$0.000370`†) | `$0.003328` | `1` (live 503) |
| *Easy baseline (strong-only)* | `gemini/gemini-3.5-flash-lite` | 10 | `4.102s` | **`4.959s`** | `256` (`246 / 10`) | `$0.000010` | `$0.000099` | `0` |

*\*`E01` included a `9.951s` local model load; warm Ollama runs `E02`–`E10` averaged **`0.101s`** (`0.068s`–`0.213s`).*  
*†Average cost across the 9 successful Gemini hard requests (excluding `H06`, which fell back to local Ollama at `$0`).*

### Detailed 20-Run Table

#### Easy Route — Sentiment Classification (10 Runs → `ollama/llama3.1:8b`)

| Run | Input Preview | Used Model | Latency (s) | Tokens (In/Out) | Cost (USD) | Routed Output | Strong Baseline Output / Latency / Cost |
| :---: | :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| E01 | This product totally changed my morning routine… | `ollama/llama3.1:8b` | 9.951 | 37 / 2 | `$0.000000` | `Positive` | `Positive` / 5.255s / `$0.000010` |
| E02 | Stopped working after two days and customer support… | `ollama/llama3.1:8b` | 0.213 | 36 / 2 | `$0.000000` | `Negative` | `Negative` / 5.111s / `$0.000009` |
| E03 | The package arrived on Tuesday in a standard card… | `ollama/llama3.1:8b` | 0.076 | 35 / 2 | `$0.000000` | `Neutral` | `Neutral` / 4.627s / `$0.000009` |
| E04 | Super intuitive setup, crisp audio, and battery… | `ollama/llama3.1:8b` | 0.074 | 39 / 2 | `$0.000000` | `Positive` | `Positive` / 4.807s / `$0.000011` |
| E05 | Way too noisy, cheaply built plastic, and definitely… | `ollama/llama3.1:8b` | 0.076 | 40 / 2 | `$0.000000` | `Negative` | `Negative` / 0.662s / `$0.000011` |
| E06 | It matches the dimensions listed on the product page. | `ollama/llama3.1:8b` | 0.068 | 34 / 2 | `$0.000000` | `Positive` | `Positive` / 5.564s / `$0.000009` |
| E07 | Sleek hardware, but the app crashes every single… | `ollama/llama3.1:8b` | 0.073 | 40 / 2 | `$0.000000` | `Negative` | `Negative` / 0.456s / `$0.000011` |
| E08 | Honestly exceeded expectations for such an afford… | `ollama/llama3.1:8b` | 0.113 | 33 / 4 | `$0.000000` | `Impressive.`* | `Positive` / 0.620s / `$0.000009` |
| E09 | I returned it within an hour because the strap… | `ollama/llama3.1:8b` | 0.075 | 36 / 2 | `$0.000000` | `Negative` | `Negative` / 8.763s / `$0.000010` |
| E10 | Standard USB-C cable, two meters long, works as… | `ollama/llama3.1:8b` | 0.143 | 37 / 5 | `$0.000000` | `Satisfactory.`* | `Positive` / 5.153s / `$0.000010` |

*\*Note: On `E08` and `E10`, `llama3.1:8b` captured the right polarity but drifted outside the strict `positive/negative/neutral` label set (whereas `gemini-3.5-flash-lite` complied 10/10).*

#### Hard Route — Bug Explanation & Fix (10 Runs → `gemini/gemini-3.5-flash-lite`)

| Run | Code Bug Pattern | Used Model | Fallback? | Latency (s) | Tokens (In/Out) | Cost (USD) | Quality Assessment |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| H01 | `avg([])` `ZeroDivisionError` | `gemini/gemini-3.5-flash-lite` | No | 6.448 | 37 / 127 | `$0.000329` | Accurate root cause + clean fix |
| H02 | Mutable default argument `tags=[]` | `gemini/gemini-3.5-flash-lite` | No | 1.271 | 42 / 143 | `$0.000370` | Accurate root cause + `None` guard fix |
| H03 | Mutating list while iterating | `gemini/gemini-3.5-flash-lite` | No | 0.945 | 65 / 105 | `$0.000282` | Accurate index-shift explanation + comprehension fix |
| H04 | Late-binding closure in list comp | `gemini/gemini-3.5-flash-lite` | No | 0.915 | 59 / 118 | `$0.000313` | Accurate late-binding explanation + `lambda i=i` fix |
| H05 | Shallow row aliasing `[[0]*3]*3` | `gemini/gemini-3.5-flash-lite` | No | 1.124 | 57 / 160 | `$0.000417` | Accurate shared-reference diagnosis + fix |
| H06 | Binary search `hi = len(arr)` off-by-one | `ollama/llama3.1:8b` | **Yes (503)** | 7.457 | 114 / 93 | `$0.000000` | **Degraded:** kept uptime, but missed `len(arr)-1` and misdiagnosed `lo = mid + 1` |
| H07 | Float equality `0.1 + 0.2 == 0.3` | `gemini/gemini-3.5-flash-lite` | No | 1.052 | 60 / 164 | `$0.000428` | Accurate IEEE-754 explanation + `math.isclose()` |
| H08 | SQL injection via f-string query | `gemini/gemini-3.5-flash-lite` | No | 1.360 | 61 / 175 | `$0.000456` | Accurate SQLi diagnosis + parameterized query |
| H09 | Unreachable `f.close()` after `return` | `gemini/gemini-3.5-flash-lite` | No | 0.756 | 56 / 138 | `$0.000362` | Accurate leak explanation + `with open(...)` fix |
| H10 | Async TOCTOU race across `await` | `gemini/gemini-3.5-flash-lite` | No | 0.854 | 57 / 142 | `$0.000372` | Accurate race condition diagnosis + `FOR UPDATE` fix |

---

## 3. Recommended Routing Policy & Projected Savings

### Observed Tradeoffs
1. **Easy tasks strongly favor local routing**: `ollama/llama3.1:8b` cut easy-task API cost by **100%** (`$0.00` vs `$0.000010/req`) and reduced median latency by **98.5%** (`0.076s` vs `4.959s` — ~65x faster once warm). The only weakness was 2/10 schema drifts (`"Impressive."`, `"Satisfactory."`), which is trivially detectable with a deterministic allow-list check.
2. **Hard tasks require the hosted strong model**: `gemini/gemini-3.5-flash-lite` scored **9/9 (100%)** on every bug it handled, whereas the live 503 fallback on `H06` proved that `llama3.1:8b` is **not accurate enough** for subtle algorithmic bug analysis (it proposed an incorrect fix that would cause an infinite loop).

### Recommended Routing Policy
1. **Easy / classification / triage tasks (`easy`)** → Route to **`ollama/llama3.1:8b`** (`$0`, ~76ms median) with a lightweight **output-schema validator** (`output.lower().strip(".") in {"positive", "negative", "neutral"}`). If validation fails (~20% edge cases like `E08`/`E10`), automatically escalate that single request to `HARD_MODEL` (or constrain generation via Ollama structured JSON/grammar).
2. **Hard / code-reasoning tasks (`hard`)** → Route to **`gemini/gemini-3.5-flash-lite`** (`$0.000370/req`, ~1.09s median).
3. **Two-tier fallback chain for hard tasks** → On a transient `503`/timeout (as observed live on `H06`), first retry once with brief backoff or fail over to a **secondary hosted strong model** (e.g., `gpt-4o-mini`), and only degrade to local `ollama/llama3.1:8b` as a last-resort availability fallback with `fallback_used=True` surfaced to callers/logs.

### Projected Savings vs. "Always Use the Strong Model"

| Workload Scenario | Always Strong (`gemini-3.5-flash-lite`) | Routed Policy (Ollama Easy + Gemini Hard) | Cost Savings | Easy Median Latency |
| :--- | :---: | :---: | :---: | :---: |
| **Easy tier only** (100k easy calls) | `$0.99` | `$0.00` (or `$0.20` w/ 20% escalation) | **100%** (**80%** w/ escalation) | `4.96s` → **`0.076s`** (-98.5%) |
| **Measured 20-run benchmark** (50% easy / 50% hard) | `$0.003427` (`$0.003797` norm.*) | `$0.003328` (`$0.003698` norm.*) | **2.88%** (`2.60%` norm.) | `4.96s` → **`0.076s`** |
| **Realistic triage mix** (90% easy / 10% hard, 100k calls) | `$4.59` | `$3.70` | **19.4%** (`$0.89 / 100k`) | `4.96s` → **`0.076s`** |
| **High-volume classification** (95% easy / 5% hard, 100k calls) | `$2.79` | `$1.85` | **33.7%** (`$0.94 / 100k`) | `4.96s` → **`0.076s`** |
| **Equal-length tasks** (80% easy / 20% hard, ~150 out tokens each) | `$36.98 / 100k` | `$7.40 / 100k` | **~80.0%** (`$29.58 / 100k`) | `~1.1s` → local `$0` |

*\*Normalized figures substitute the mean Gemini hard cost (`$0.000370`) for `H06` to remove the one-off 503 fallback skew. The modest 2.88% dollar reduction on the raw 50/50 split is an honest consequence of output-token asymmetry (1 token vs. ~141 tokens per request): hard reasoning calls dominate token spend, so total bill savings scale directly with the share of high-volume easy traffic and output length.*

---

## 4. What I Learned

Treating model calls as shared team infrastructure through a single LiteLLM gateway immediately decoupled application features from vendor lock-in: when Google AI Studio deprecated `gemini-2.5-flash` for new keys during setup, migrating the entire app to `gemini-3.5-flash-lite` was a one-line config change instead of a codebase-wide refactor. Putting telemetry and fallback behind one choke point also proved its worth in real time when a genuine HTTP 503 hit `H06` mid-benchmark, keeping the pipeline alive instead of crashing the run. Equally important, inspecting the actual fallback output revealed a core operational tradeoff—availability fallback is not quality equivalence, because a smaller local model can silently produce a wrong bug fix even while returning HTTP 200. Finally, measuring real tokens and latencies showed that routing decisions must be grounded in workload mix and validation rules rather than intuition alone, since local models can cut easy-tier latency by ~65x and eliminate API spend while hard reasoning calls remain the primary cost driver.
