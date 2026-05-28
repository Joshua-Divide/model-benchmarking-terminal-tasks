# harbor-task feature-flag-causal-rollout-merger
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY flagmerge/ /workspace/flagmerge/

RUN mkdir -p /logs/verifier
