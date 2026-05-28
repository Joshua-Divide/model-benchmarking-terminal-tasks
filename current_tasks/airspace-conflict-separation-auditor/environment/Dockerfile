# harbor-task airspace-conflict-separation-auditor
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY airspaceaudit/ /workspace/airspaceaudit/

RUN mkdir -p /logs/verifier
