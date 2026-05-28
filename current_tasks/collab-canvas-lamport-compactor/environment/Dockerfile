# harbor-task collab-canvas-lamport-compactor
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY canvasclock/ /workspace/canvasclock/

RUN mkdir -p /logs/verifier
