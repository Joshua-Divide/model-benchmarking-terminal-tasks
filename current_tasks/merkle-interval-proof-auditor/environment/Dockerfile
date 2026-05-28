# harbor-task merkle-interval-proof-auditor
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY merkleaudit/ /workspace/merkleaudit/

RUN mkdir -p /logs/verifier
