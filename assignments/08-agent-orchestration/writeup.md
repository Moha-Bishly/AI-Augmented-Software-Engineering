# Week 8 — Agent Orchestration: The Recipe Box Sprint

- **Submission Branch:** `week8-agent-orchestration` (branched cleanly from `upstream/main` at `6960cbc`)
- **Starter App Directory:** `assignments/08-agent-orchestration/starter/`
- **Orchestration Environment:** Antigravity (Coordinator + concurrent subagents + specialized read/write Generator and read-only Critic agents) with `git worktree` isolation
- **Final Test Suite:** `18 passed` (`pytest -v`, Python 3.12.10, pytest 9.2.0)

---

## 1. Part I — Concurrent Agents via Git Worktrees

### Selected Tasks (from `docs/TASKS.md`)
1. **Task 1 — Shopping list (`task-a`)**: `GET /shopping-list?ids=1,2,3` merges the ingredients of the given recipes into a de-duplicated list preserving request order (case-insensitive / whitespace-trimmed deduplication, HTTP `400` on missing/malformed IDs, HTTP `404` listing unknown recipe IDs).
2. **Task 2 — Tag filter (`task-b`)**: `GET /recipes?tag=breakfast` filters recipes by exact case-insensitive, whitespace-trimmed tag match while falling back to all recipes when `tag` is omitted or blank.

### Worktree Setup & Parallel Execution
Starting from the clean `week8-agent-orchestration` branch (with all 3 baseline tests passing), I created two isolated git worktrees side by side:

```powershell
git worktree add ../recipe-task-a -b task-a
git worktree add ../recipe-task-b -b task-b
git worktree list
```

```text
C:/Users/maste/OneDrive/Desktop/Nanoscience and Engineering/AI-Augmented-Software-Engineering 6960cbc [week8-agent-orchestration]
C:/Users/maste/OneDrive/Desktop/Nanoscience and Engineering/recipe-task-a                     6960cbc [task-a]
C:/Users/maste/OneDrive/Desktop/Nanoscience and Engineering/recipe-task-b                     6960cbc [task-b]
```

Two subagents were launched in the **same turn** to run concurrently, each strictly scoped to its own worktree directory:

| Agent | Worktree & Branch | Task | Commit | Completed (UTC) | Isolated `pytest` |
| --- | --- | --- | --- | --- | --- |
| **Agent A** | `../recipe-task-a` (`task-a`) | Task 1: Shopping list | `0f4406f` | `17:10:55Z` | 7 passed (`0.73s`) |
| **Agent B** | `../recipe-task-b` (`task-b`) | Task 2: Tag filter | `750e808` | `17:10:47Z` | 7 passed (`0.92s`) |

Both agents finished within 8 seconds of each other without touching each other's filesystem state or SQLite database.

### Merging, Collisions, and Risks Observed
I integrated both branches back into `week8-agent-orchestration` using `--no-ff` merges to preserve the parallel branch history:

```powershell
git merge --no-ff task-a -m "Merge branch 'task-a' (Shopping list)"
git merge --no-ff task-b -m "Merge branch 'task-b' (Tag filter)"
```

Resulting git topology:

```text
*   baf6635 Merge branch 'task-b' (Tag filter) and resolve test_main.py conflict
|\
| * 750e808 feat(tag-filter): support tag query parameter on GET /recipes
* |   3e86b10 Merge branch 'task-a' (Shopping list)
|\ \
| |/
|/|
| * 0f4406f feat(shopping-list): add GET /shopping-list endpoint with tests
|/
*   6960cbc Merge pull request #461 from scottyUX/add-week-8-slides
```

**How collisions were prevented & what still collided:**
- **Zero live file or DB clobbering during execution:** Because each worktree had its own directory, working copy, and `starter/recipes.db`, running `pytest` simultaneously in both worktrees never hit SQLite lock contention or overwritten edits.
- **`main.py` auto-merged cleanly:** Agent B modified `list_recipes` in the middle of `main.py`, while Agent A added `_parse_recipe_ids` and `get_shopping_list` at the bottom of `main.py`, so Git's `ort` merge strategy combined them with zero conflicts.
- **Expected append conflict in `test_main.py`:** Both agents appended 4 new tests to the bottom of `test_main.py` (lines 35+), producing a real `CONFLICT (content)` when merging `task-b`. Resolving it was straightforward (keeping both test blocks and removing conflict markers), after which all **11 combined tests passed (`0.93s`)**.
- **Risk & Windows/OneDrive note:** Even with independent features, shared monolithic files (`test_main.py`, or shared schema migrations like adding a column) remain merge hotspots; splitting tests by feature module (e.g., `test_shopping_list.py`, `test_tag_filter.py`) would eliminate append conflicts entirely. On Windows inside a OneDrive-synced directory, `git worktree remove` also encountered a transient file-lock `Permission denied` error on `.git/worktrees/*` metadata until the subagent processes exited and the worktree folders were removed cleanly.

---

## 2. Part II — Generator–Critic Loop (Task 3: Ingredient Scaling)

### Task & Evaluation Rubric
- **Task:** `GET /recipes/{id}/scaled?factor=2` returns the recipe with ingredient quantities scaled (e.g., `"200 g flour"` -> `"400 g flour"`).
- **Agents:** Two distinct specialized subagents:
  - **Generator (`recipe-generator`)** — write-enabled for `starter/main.py` and `starter/test_main.py`, able to run `pytest`, **not** allowed to commit to git.
  - **Critic (`recipe-critic`)** — **strictly read-only** (`EnableWriteTools: false`), unable to modify files or execute mutating commands.
- **Rubric:**
  1. **Correctness & Edge Cases** — parsing integers, decimals, fractions, mixed numbers, attached units, ranges, malformed inputs, non-numeric ingredients; exact arithmetic & clean fixed-point formatting; strict `factor` validation (`<= 0`, `NaN`, `inf`, missing, extreme exponents); `404` on unknown recipe; non-mutation of SQLite DB.
  2. **Tests** — isolated DB fixtures, thorough happy-path + edge-case + error coverage, explicit DB non-mutation checks.
  3. **Clarity & Maintainability** — decomposed, well-typed helpers, explicit Pydantic response schema, clear docstrings.

### Full Generator–Critic Transcript (2 Revision Rounds + Final Sign-Off)

#### Round 1 — Generator Initial Draft
> **Prompt to Generator:** Implement Task 3 (`GET /recipes/{id}/scaled?factor=2`) cleanly in `main.py` with initial tests in `test_main.py`, run `pytest -v`, and report for Critic review.
>
> **Generator Summary:**
> - Added `GET /recipes/{recipe_id}/scaled` accepting `factor: float = 1.0`, rejecting `factor <= 0` with HTTP `400`, and reusing `get_recipe(recipe_id)` for `404`.
> - Added `_LEADING_QTY_RE = re.compile(r"^(\s*)(\d+(?:\.\d+)?)(.*)$")`, `_format_quantity` (using `f"{value:g}"`), and `_scale_ingredient` using `float(qty_str) * factor`.
> - Added 4 initial tests (`test_scale_recipe_quantities`, `test_scale_recipe_default_factor`, `test_scale_recipe_unknown_id_404`, `test_scale_recipe_non_positive_factor_400`).
> - **Pytest:** `15 passed in 1.01s`.

#### Critique Round 1 — Critic (`CHANGES REQUESTED`)
> **Rubric Verdict:**
> - Correctness & Edge Cases: `NEEDS REVISION`
> - Tests: `NEEDS REVISION`
> - Clarity & Maintainability: `NEEDS REVISION`
>
> **Findings:**
> 1. `[MUST FIX]` **Fractions and mixed numbers are misparsed and corrupted (`main.py` L108–123):** `_LEADING_QTY_RE` turns `"1/2 cup sugar"` * 2 into `"2/2 cup sugar"` and `"1 1/2 cups flour"` * 2 into `"2 1/2 cups flour"`. Must handle mixed numbers, simple fractions, decimals/integers, attached units (`"200g flour"`, `"1/2tsp salt"`), and zero denominators (`"1/0 cup water"` left unscaled).
> 2. `[MUST FIX]` **`NaN` and `+inf` factors bypass validation (`main.py` L126–129):** `float("nan") <= 0` and `float("inf") <= 0` evaluate to `False`, returning HTTP `200` with `"nan g flour"` / `"inf g flour"`. Must reject non-finite values explicitly.
> 3. `[MUST FIX]` **Missing `factor` is silently accepted (`main.py` L127):** Defaulting `factor: float = 1.0` allows `GET /recipes/{id}/scaled` without a `factor`. Require `factor` and reject missing/blank/non-numeric values with `400` via `_parse_factor(factor: str | None)`.
> 4. `[MUST FIX]` **Float drift and `:g` scientific notation (`main.py` L111–122):** `float` introduces drift (`0.1 * 3 -> 0.30000000000000004`), while `:g` truncates `"123456.75"` to `"123457"` and outputs `"1e+06"` / `"5e-05"`. Switch to `fractions.Fraction` + fixed-point formatting without scientific notation.
> 5. `[MUST FIX]` **Critical test gaps (`test_main.py` L198–266):** Missing DB non-mutation check (`GET /recipes/{id}` after `/scaled`), fractions/mixed numbers/attached units/zero-denominator/later-number tests, precision/formatting tests, and `nan`/`inf`/missing/non-numeric factor tests.
> 6. `[SHOULD FIX]` **Helper decomposition & typing (`main.py` L108–134):** Split into `_parse_factor`, `_parse_quantity`, `_format_quantity`, `_scale_ingredient`, and annotate `get_scaled_recipe`.
> 7. `[SHOULD FIX]` **Duplicated DB isolation boilerplate (`test_main.py` L198–256):** Extract a shared `isolated_db` pytest fixture.
>
> **Overall Decision:** `CHANGES REQUESTED`

#### Revision Round 1 — Generator
> **Generator Changes:**
> - Updated `_LEADING_QTY_RE` and added `_parse_quantity` using `fractions.Fraction` to handle mixed numbers, fractions, integers, decimals, attached units, and zero-denominator guards.
> - Added `_parse_factor(factor: str | None) -> Fraction` backed by `Decimal`, rejecting missing, blank, underscore, non-numeric, `NaN`, `inf`, `-inf`, and `<= 0` with HTTP `400`.
> - Implemented `_terminating_decimal_places` and fixed-point `_format_quantity` (exact for terminating decimals, `Decimal.quantize(Decimal("0.0001"))` for repeating fractions).
> - Extracted `isolated_db` fixture and expanded tests to 6 comprehensive scaling test functions covering fractions, edge cases, fixed-point formatting, DB non-mutation, `404`, and invalid factors.
> - **Pytest:** `17 passed in 1.08s`.

#### Critique Round 2 — Critic (`CHANGES REQUESTED`)
> **Rubric Verdict:**
> - Correctness & Edge Cases: `NEEDS REVISION`
> - Tests: `NEEDS REVISION`
> - Clarity & Maintainability: `NEEDS REVISION`
>
> **Findings (deeper audit):**
> 1. `[MUST FIX]` **`Decimal.quantize` crashes with HTTP 500 (`decimal.InvalidOperation`) on large repeating fractions (`main.py` L185–191):** Python's default `Decimal` context has `prec = 28`, so non-terminating fractions `>= 10**24` (e.g., `"10000000000000000000000000/3 cup oil"`) crash `quantize(Decimal("0.0001"))`. Replace with pure arbitrary-precision integer `divmod` half-up rounding on `Fraction`.
> 2. `[MUST FIX]` **Extreme-exponent `factor` values cause CPU/memory DoS or HTTP 500 (`main.py` L127–144, L157–183):** `factor=1e10000` hits Python's 4300-digit `int_max_str_digits` `ValueError` (HTTP `500`), and `factor=1e-1000000` loops 1,000,000 times in `_terminating_decimal_places`. Enforce finite bounds on `factor` (`[1e-9, 1e9]`) and cap exact decimal places before falling back to 4-decimal rounding.
> 3. `[MUST FIX]` **Regex corrupts numeric ranges and backtracks on malformed mixed fractions (`main.py` L110–112):**
>    - `"1-2 cups flour"` * 3 turned into `"3-2 cups flour"` (same for en-dash `"1–2 cups flour"`).
>    - `"1 1/2/3 cup"` * 2 backtracked from the mixed-fraction alternative to `\d+` and produced `"2 1/2/3 cup"`.
>    - Missing `re.DOTALL` left multiline `"200 g flour\nsifted"` unscaled.
> 4. `[MUST FIX]` **Missing tests (`test_main.py` L263–389):** Add tests for extreme factors (`1e100`, `1e10000`, `1e-10000`), large repeating fractions, malformed prefixes (`"1/2/3"`, `"1 1/2/3"`, `"1 1/2.5"`, `"1.2.3"`, `"-1 cup"`), ranges (`"1-2 cups"`, `"1–2 cups"`), hyphenated units (`"2-inch ginger"`), leading-dot decimals (`".5 tsp"`), trailing whitespace, and multiline strings.
> 5. `[SHOULD FIX]` **Response schema & docstrings (`main.py` L53–57, L115–214):** Define `RecipeOut(BaseModel)` as `response_model` / return type for `get_scaled_recipe` and add concise docstrings to the scaling helpers and endpoint.
>
> **Overall Decision:** `CHANGES REQUESTED`

#### Revision Round 2 — Generator
> **Generator Changes:**
> - Replaced `Decimal.quantize` with pure arbitrary-precision integer `divmod` half-up rounding (`_ROUNDED_DECIMAL_PLACES = 4`), eliminating `InvalidOperation` at any magnitude.
> - Bounded `_parse_factor` to `[1e-9, 1e9]` with `_MAX_NUMBER_STR_LEN = 1000`, capped `_terminating_decimal_places` at 12 places, and guarded ingredient token lengths against DoS.
> - Replaced the backtracking regex with greedy ASCII token extraction (`_extract_quantity`, `_parse_fraction_token`, `_parse_simple_quantity`) with `re.ASCII | re.DOTALL`: scales both endpoints of numeric ranges (`"1-2 cups"` -> `"3-6 cups"`, `"1–2 cups"` -> `"3–6 cups"`), scales only the leading quantity of hyphenated units (`"2-inch ginger"` -> `"6-inch ginger"`), preserves leading/trailing whitespace and multiline text, and leaves all malformed prefixes (`"1/2/3"`, `"1 1/2/3"`, `"1 1/2.5"`, `"1.2.3"`, `"-1"`, `"1-2-3"`, `"1-1/0"`, non-ASCII digits) completely unchanged.
> - Added `RecipeOut(BaseModel)` as `response_model=RecipeOut` on `get_scaled_recipe` and documented all scaling helpers/endpoint.
> - Added `test_scale_recipe_ranges_and_malformed_prefixes` and expanded edge-case, formatting, and invalid-factor tests.
> - **Pytest:** `18 passed in 1.07s`.

#### Critique Round 3 — Critic Final Verification (`APPROVED`)
> **Rubric Verdict:**
> - **Correctness & Edge Cases**: `PASS`
> - **Tests**: `PASS`
> - **Clarity & Maintainability**: `PASS`
>
> **Verification Summary:** Confirmed arbitrary-precision integer rounding (`10**25 / 3` -> `"3333333333333333333333333.3333"`), bounded factor validation (`[1e-9, 1e9]`) and 12-place exact cap preventing DoS/HTTP 500, non-backtracking greedy token parser with clean range and hyphenated-unit behavior, isolated and comprehensive test coverage, and `RecipeOut` typing + docstrings.
>
> **Findings:** None.
> **Overall Decision:** **`APPROVED`**

---

## 3. Agent Autonomy Levels & Supervision

| Agent Role | Autonomy Level Allowed | Hard Boundaries / Restrictions | How I Supervised |
| --- | --- | --- | --- |
| **Part I — Agent A (`task-a`) & Agent B (`task-b`)** | **High within sandboxed worktree:** read/edit code & tests, execute `pytest`, and commit to their own feature branch (`task-a` / `task-b`). | Strictly forbidden from touching the main repo directory, the sibling worktree, or pushing to remote. | Reviewed both commits and pytest logs, performed the `--no-ff` merges myself, manually inspected and resolved the `test_main.py` conflict, ran the combined 11-test suite, and pruned the temporary worktrees. |
| **Part II — Generator (`recipe-generator`)** | **Medium (edit + test only):** read/edit `starter/main.py` and `starter/test_main.py` and run `pytest -v`. | **No git commit or push permissions**; could not touch files outside `starter/`. | Routed specifications and verbatim Critic findings between rounds, verified `pytest -v` output after every round, and only committed (`8334004`) after Critic sign-off and my own final test run. |
| **Part II — Critic (`recipe-critic`)** | **Read-only (`EnableWriteTools: false`):** read source/test files and produce rubric-scored reviews. | Zero file-write or shell-execution privileges — prevented the Critic from silently editing code or rubber-stamping without clear written rationale. | Defined the 3-part rubric up front, required line-referenced `[MUST FIX]` / `[SHOULD FIX]` findings, and prompted a deeper second-pass audit rather than stopping after basic happy-path checks. |

---

## 4. What I Learned

Isolating concurrent agents in separate `git worktree` directories eliminates live file and database collisions while letting parallel tasks finish in roughly half the wall-clock time, though shared files like `test_main.py` still require deliberate merge supervision. Separating execution from evaluation in a generator–critic loop — specifically giving the Critic read-only permissions and a concrete rubric — proved far more effective than single-pass coding, catching subtle bugs like fraction corruption, `NaN`/`inf` bypasses, `Decimal.quantize` HTTP 500 overflows, regex backtracking on malformed prefixes, and extreme-exponent DoS vectors across two genuine revision rounds. Limiting each agent's autonomy to the minimum scope needed (worktree-scoped commits for parallel workers, edit-only for the Generator, read-only for the Critic, and supervisor-gated merges and pushes) keeps multi-agent workflows fast without sacrificing code quality or repository hygiene.
