# harbor-task pg-explain-cost-analyzer
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY pgcost/ /workspace/pgcost/

RUN mkdir -p /logs/verifier
