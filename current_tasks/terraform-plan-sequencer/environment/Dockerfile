# harbor-task terraform-plan-sequencer
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY tfseq/ /workspace/tfseq/

RUN mkdir -p /logs/verifier
