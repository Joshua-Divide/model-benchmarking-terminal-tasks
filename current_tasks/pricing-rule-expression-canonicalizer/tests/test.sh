# harbor-task pricing-rule-expression-canonicalizer
#!/usr/bin/env bash
set -u

# System-wide Python in the container image is what we use.
mkdir -p /logs/verifier 2>/dev/null || mkdir -p .logs/verifier
if [ -d /logs/verifier ] && [ -w /logs/verifier ]; then
  reward_file=/logs/verifier/reward.txt
else
  reward_file=.logs/verifier/reward.txt
fi

python_bin="$(command -v python || command -v python3)"
tests_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "${TASK_ROOT:-}" "$PWD" "$tests_dir/.." "/workspace" "/app" "/task"; do
  if [ -n "$candidate" ] && [ -f "$candidate/pricingexpr/canonicalize.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done

if [ -z "$task_root" ]; then
  echo "could not locate task root containing pricingexpr/canonicalize.py" >&2
  "$python_bin" -m pytest -q "$tests_dir"
  printf '0\n' > "$reward_file"
  exit 0
fi

export TASK_ROOT="$task_root"
if PYTHONPATH="$TASK_ROOT" "$python_bin" -m pytest -q "$tests_dir"; then
  printf '1\n' > "$reward_file"
else
  printf '0\n' > "$reward_file"
fi
