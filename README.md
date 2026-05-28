# Model Benchmarking Terminal Tasks

This repository contains Terminal-Bench/Harbor-style benchmark tasks for evaluating coding agents and command-line model performance.

The task set is organized as self-contained repair tasks. Each task provides a broken starter implementation, a Docker build context, tests, and an oracle solution script. The tasks are designed to require real generalized domain logic rather than fixture-specific string matching.

## Contents

- `current_tasks/` contains 75 task directories.
- `current_tasks/*.zip` contains 75 upload-ready task archives. Each archive has the task directory as its top-level entry.
- `TASK_AUTHORING_GUIDE.md` documents the task authoring rules used for this collection.

## Task Layout

Each benchmark task uses this structure:

```text
task-name/
  instruction.md
  task.toml
  environment/
    Dockerfile
    package_under_test/
  package_under_test/
  solution/
    solve.sh
  tests/
    test.sh
    test_*.py
```

Important conventions:

- `instruction.md` documents the required behavior, CLI contract, input JSON, and output JSON schema.
- `task.toml` contains benchmark metadata, difficulty, timeouts, and verifier settings.
- `environment/Dockerfile` builds the runtime image and installs test dependencies.
- `tests/test.sh` runs pytest and writes reward status to `/logs/verifier/reward.txt`.
- `solution/solve.sh` is the oracle repair script used to validate that the task is solvable.

## Running a Task Locally

From a task directory:

```bash
cd current_tasks/crdt-orset-delta-reconciler

# Starter should fail the verifier.
bash tests/test.sh

# Apply the oracle fix.
bash solution/solve.sh

# Oracle should pass the verifier.
bash tests/test.sh
```

The verifier writes:

- `1` to `/logs/verifier/reward.txt` when tests pass.
- `0` when tests fail.

If `/logs/verifier` is not writable on your machine, the bundled `test.sh` scripts fall back to `.logs/verifier/reward.txt` for local development.

## Docker Build Check

Each task image can be built from its `environment/` directory:

```bash
docker build current_tasks/crdt-orset-delta-reconciler/environment
```

The Docker images intentionally include the starter code and test dependencies, but not the task tests or oracle solution.

## Using the Zip Archives

The zip files under `current_tasks/` are ready for benchmark upload flows that expect one archive per task:

```bash
unzip -l current_tasks/crdt-orset-delta-reconciler.zip
```

The archive should list `crdt-orset-delta-reconciler/` as the top-level directory.

## Validated Task Set

The newest expert task batch contains 40 additional tasks. Each has 12 pytest-collected tests, a failing starter, a passing oracle, and a Dockerfile with pinned verifier dependencies.

| Task | Domain |
| --- | --- |
| `crdt-orset-delta-reconciler` | CRDT observed-remove set reconciliation |
| `edge-command-causal-deduplicator` | IoT command causality |
| `collab-canvas-lamport-compactor` | Collaborative canvas causal compaction |
| `feature-flag-causal-rollout-merger` | Feature flag causal rollout merging |
| `raft-log-snapshot-installer` | Raft log and snapshot repair |
| `event-sourced-projection-replayer` | Event-sourced projection replay |
| `audit-log-segment-checkpointer` | Append-only audit segment checkpointing |
| `blockchain-fork-choice-finalizer` | Fork-choice finalization |
| `merkle-interval-proof-auditor` | Merkle interval proof auditing |
| `backup-manifest-inclusion-verifier` | Backup manifest inclusion proofs |
| `artifact-cas-retention-marker` | Artifact CAS retention proofing |
| `notarized-bundle-proof-validator` | Notarized bundle proof validation |
| `protobuf-wire-presence-upgrader` | Protocol buffer wire presence upgrade |
| `asn1-ber-length-normalizer` | ASN.1 BER length normalization |
| `dhcp-option-overload-decoder` | DHCP option overload decoding |
| `ble-advertisement-field-normalizer` | Bluetooth advertisement field normalization |
| `wasm-control-flow-stack-verifier` | WebAssembly control-flow stack verification |
| `ebpf-helper-state-joiner` | eBPF helper stack-state joining |
| `shader-bytecode-resource-binder` | Shader bytecode resource binding |
| `plc-ladder-stack-simulator` | PLC ladder stack simulation |
| `nftables-rule-shadow-detector` | nftables rule shadow detection |
| `airspace-conflict-separation-auditor` | Airspace separation coverage auditing |
| `railway-interlocking-route-locker` | Railway interlocking route locking |
| `emergency-dispatch-coverage-planner` | Emergency dispatch coverage planning |
| `systemd-unit-ordering-analyzer` | systemd unit ordering |
| `release-train-gate-toposorter` | Release train gate ordering |
| `data-center-maintenance-orderer` | Data-center maintenance ordering |
| `clinical-protocol-dependency-checker` | Clinical protocol dependency checking |
| `cmake-generator-expression-reducer` | CMake generator expression reduction |
| `feature-targeting-expression-evaluator` | Feature targeting expression evaluation |
| `pricing-rule-expression-canonicalizer` | Pricing rule expression canonicalization |
| `access-decision-expression-tracer` | Access decision expression tracing |
| `hls-discontinuity-window-planner` | HLS discontinuity window planning |
| `mpegts-continuity-pcr-auditor` | MPEG-TS continuity and PCR auditing |
| `telemetry-rollover-sessionizer` | Telemetry rollover sessionization |
| `market-data-sequence-gap-auditor` | Market data sequence gap auditing |
| `robot-arm-trajectory-retimer` | Robot arm trajectory retiming |
| `power-grid-outage-crew-scheduler` | Power grid outage crew scheduling |
| `hospital-infusion-chair-scheduler` | Hospital infusion chair scheduling |
| `fab-lot-tool-dispatcher` | Semiconductor fab lot dispatching |

## Validation Summary

The 40-task expert batch was checked with:

```bash
python -m py_compile current_tasks/*/tests/test_*.py
bash -n current_tasks/*/tests/test.sh
bash -n current_tasks/*/solution/solve.sh
docker build current_tasks/<task>/environment
```

For each of those 40 tasks:

- NOP verifier run failed, as expected.
- Oracle run passed.
- Pytest collected 12 tests.
- Docker build completed.

## License

No license has been selected yet. Add a license before redistributing or accepting external contributions.
