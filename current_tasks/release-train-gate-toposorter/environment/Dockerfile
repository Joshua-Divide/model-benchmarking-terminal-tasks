# harbor-task release-train-gate-toposorter
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY releasegate/ /workspace/releasegate/

RUN mkdir -p /logs/verifier
