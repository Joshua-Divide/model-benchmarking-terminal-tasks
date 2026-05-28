# Harbor Task Authoring Guide

This is the checklist I would use before uploading another Harbor / Terminal-Bench task. It includes the official requirements plus the problems we hit while making `ledger_reversal_reconcile`.

## Submission Flow

1. Build the task locally in the required directory layout.
2. Zip the whole task directory, not the files inside it.
3. Upload the zip from the Harbor submissions page.
4. Enter a short domain during upload. It can be broad, such as `data engineering`, `security`, `finance automation`, `sysadmin`, or `scientific computing`.
5. Read the automated check output. Patch the task and re-upload until the checks pass.

## Required Layout

```text
your-task-name/
  instruction.md
  task.toml
  environment/
    Dockerfile
  solution/
    solve.sh
  tests/
    test.sh
    test_*.py
```

Task names should only use letters, numbers, underscores, hyphens, and dots. Avoid spaces, slashes, shell characters, and non-ASCII characters.

## `instruction.md`

Write the task prompt for the agent. It should describe the real broken workflow, where to start, the behavior expected after the fix, and what not to change.

Include:

- The relevant file path as an absolute `/workspace/...` path. Relative paths such as `ledgerfixer/reconcile.py` can fail `check-task-absolute-path.sh`.
- The command or CLI shape the agent is expected to preserve.
- Input format, important columns, and output sections.
- The exact output schema when the tests validate structured data. For JSON, name the object fields, not only the top-level sections.
- Enough domain behavior to solve the task from the repository.

Avoid:

- Test names.
- Exact hidden samples.
- Oracle behavior.
- References to `solution/solve.sh`.
- Reward file details.
- A full copy of every assertion from the tests.

For this ledger task, the rubric flagged the original prompt because it mentioned `accounts`, `currency_totals`, and `exceptions`, but did not explicitly document fields like `net_cents`, `transaction_count`, `first_posted_at`, and `last_posted_at`. If tests assert a schema, the prompt should describe that schema.

## `task.toml`

Fill all required metadata. A minimal complete shape for this style of task is:

```toml
[metadata]
author_name = "your-name"
author_email = "you@example.com"
difficulty = "expert"
category = "data-engineering"
tags = ["python", "csv", "json", "bugfix"]
difficulty_explanation = "Explain why a partial or naive solution is likely to fail."
solution_explanation = "Explain the intended class of solution without leaking the oracle."
verification_explanation = "Explain what the verifier checks at a behavior level."
expert_time_estimate_hours = 4
human_solve_time = "4+ hours"
requires_internet = false
repo_type = "python"
task_type = "bugfix"
verifier_runtime_sec = 1

[verifier]
timeout_sec = 3000

[agent]
timeout_sec = 3600

[environment]
build_timeout_sec = 1800.0
cpus = 1
memory_mb = 4096
storage_mb = 10240
```

The check that failed earlier was `check-task-fields.sh`; the missing fields were `difficulty_explanation`, `solution_explanation`, `verification_explanation`, and `expert_time_estimate_hours`.

## Docker Environment

Harbor builds the Docker image with `environment/` as the build context. That means paths in `COPY` and `ADD` are relative to `environment/`, not the task root.

Good:

```dockerfile
COPY ledgerfixer/ /workspace/ledgerfixer/
```

Bad:

```dockerfile
COPY environment/ledgerfixer/ /workspace/ledgerfixer/
```

Do not copy `tests/`, `solution/`, verifier output, logs, or reward files into the image. If using broad `COPY` rules, add a `.dockerignore`.

Install test dependencies in the Dockerfile, not at runtime in `tests/test.sh`. For this task, `pytest` belongs in the image:

```dockerfile
RUN python -m pip install --no-cache-dir pytest
```

## `tests/test.sh`

The test runner must run pytest and print pytest output to stdout. Harbor counts tests by reading the pytest console summary. If `test.sh` exits before pytest runs, Harbor can report `No pytest results detected (0/0)`.

Requirements:

- Write `1` or `0` to `/logs/verifier/reward.txt`.
- Do not hardcode success.
- Do not install packages from the internet.
- Let pytest run even when a setup precondition is missing. If the task root cannot be found, print the problem and still invoke pytest so the harness sees pytest output.
- **If `test.sh` uses plain system Python** instead of `uv`, `npm`, `npx`, or `pnpm`, **you must mention `system-wide` or `global`** in `task.toml` or `instruction.md`; otherwise `check-test-sh-sanity.sh` will fail every task that uses stock CPython.

This is the single most common failure across newly-authored Python tasks. The check is purely a substring scan; it does not care *where* the word appears, only *that* it appears. A copy-pasteable sentence to drop near the top of `instruction.md` (right before the `## CLI` section):

```markdown
The verifier runs pytest with the system-wide Python interpreter installed
in the task image. Use only the Python standard library.
```

Equivalently, append it to `verification_explanation` in `task.toml`:

```toml
verification_explanation = "...; the verifier runs pytest with the system-wide Python interpreter installed in the task image."
```

The earlier failure looked like:

```text
check-test-sh-sanity.sh: lacks 'uv' or 'npm/npx/pnpm', and task.toml/instruction.md doesn't mention 'global' or 'system-wide'
```

Either of the two snippets above clears the check. Pick one and use it consistently across every task; do not skip it just because the task is "obvious" — the rubric runner does not read your mind, it greps.

## Pytest Files

Use at least six `def test_*` functions across `tests/test_*.py`. Keep the tests black-box where possible: run the task command, inspect its output, and assert behavior.

Good tests usually cover:

- The basic success path.
- A realistic broken case.
- Edge cases that a naive solution would miss.
- Sorting or determinism when output order matters.
- Error or exception records when the task asks for them.

For structured output, tests can assert exact JSON fields, but then `instruction.md` must document the schema clearly enough that an agent does not have to reverse-engineer it from tests.

## Oracle Solution

`solution/solve.sh` should apply the intended fix. It can edit source files, but it must not modify tests, forge `/logs/verifier/reward.txt`, or depend on hidden local state.

Make `solve.sh` robust to the working directory. In practice, check likely roots such as:

```bash
"$PWD"
"$script_dir/.."
"/workspace"
"/app"
"/task"
```

The earlier oracle failure had little detail, so the fix was to reproduce the pipeline locally and make both the test runner and oracle locate the task root reliably.

## Local Checks

Run these before zipping:

```bash
cd /path/to/your-task-name

bash -n solution/solve.sh
bash -n tests/test.sh
python -m py_compile tests/test_outputs.py
python -c "import tomllib; tomllib.load(open('task.toml','rb'))"
docker build environment/
```

Then run the NOP and oracle loop. Remove the reward file between runs:

```bash
cd /path/to/your-task-name

rm -f /logs/verifier/reward.txt
bash tests/test.sh
cat /logs/verifier/reward.txt   # expect 0

rm -f /logs/verifier/reward.txt
bash solution/solve.sh
bash tests/test.sh
cat /logs/verifier/reward.txt   # expect 1
```

If local permissions prevent writing `/logs/verifier/reward.txt`, use the container or a fallback local log path only for development. The uploaded task still needs to write `/logs/verifier/reward.txt` in Harbor.

If Harbor CLI is available, run:

```bash
harbor run -p /path/to/your-task-name -a oracle
harbor view jobs
```

## NOP / Oracle Expectations

NOP means tests are run before the solution is applied. It should fail and write reward `0`.

Oracle means `solution/solve.sh` is applied and then tests are run. It should pass all tests and write reward `1`.

If NOP passes, the task is too weak or the starter code already satisfies the tests.

If oracle fails, the solution is wrong, the environment differs from local assumptions, or the runner cannot find the source files. In this task, one failure came from the Docker image not containing `ledgerfixer/reconcile.py` because Harbor builds from `environment/`, not from the task root.

If Harbor reports `0/0` tests, fix `tests/test.sh` so pytest actually runs and prints its normal summary.

## Difficulty Calibration

Terminal-Bench difficulty is judged by repeated agent attempts. The target band described for this work was:

- Sonnet-style runs should fail consistently.
- Opus should pass only some of the time, roughly one to three successes out of five.

More tests do not automatically make a task better. Add tests for distinct behavior that prevents shallow fixes:

- Interacting rules where order matters.
- Cycles or stale references.
- Deterministic output.
- Exact arithmetic.
- Cases where a plausible partial fix produces believable but wrong output.

Avoid making the task hard because the environment is broken, dependencies are missing, paths are confusing, or the prompt hides the core requirement. Difficulty should come from the engineering problem, not verifier fragility.

## Common Failures We Hit

`check-task-fields.sh`
: `task.toml` was missing required explanatory fields. Add all required metadata, not only resource limits.

`check-test-sh-sanity.sh`
: `tests/test.sh` used system Python without mentioning `system-wide` or `global`. Mention it in metadata or the prompt, or use an expected package runner.

Oracle did not pass
: Reproduce locally in a clean environment. Check cwd assumptions, copied files, and whether `solve.sh` actually modifies the source path used by pytest.

No pytest results detected
: `test.sh` printed an error and exited before pytest. Always run pytest and let its summary reach stdout.

Could not locate task root
: The image did not contain the starter source because the Docker build context was misunderstood. Copy source files from inside `environment/` into `/workspace`.

`check-task-absolute-path.sh`
: The prompt used a relative source path. Use `/workspace/...` paths in `instruction.md`.

Structured data schema review failure
: The prompt named output sections but not their fields. Document the schema when tests depend on it.

AI detection advisory
: The task prompt should sound like a real maintainer report, but do not sacrifice required technical detail. If the detector is blocking, rewrite the prose manually and avoid generic phrases.

## Packaging

Clean generated files before zipping:

```bash
cd /path/to
rm -rf your-task-name/.logs \
       your-task-name/.pytest_cache \
       your-task-name/**/__pycache__
rm -f your-task-name.zip
zip -r your-task-name.zip your-task-name \
  -x '*/.logs/*' '*/__pycache__/*' '*/.pytest_cache/*' '*.pyc' '*.DS_Store'
```

Open the zip listing before upload and confirm it contains exactly one top-level task directory.

## Final Pre-Upload Checklist

- `instruction.md` describes the behavior and schema without leaking tests or oracle details.
- `task.toml` parses and includes all required fields.
- `environment/Dockerfile` builds with `environment/` as context.
- Test dependencies are installed in the image.
- `tests/test.sh` runs pytest and writes the reward file.
- There are at least six pytest test functions.
- NOP fails with reward `0`.
- Oracle passes with reward `1`.
- The zip has one clean top-level task directory.
