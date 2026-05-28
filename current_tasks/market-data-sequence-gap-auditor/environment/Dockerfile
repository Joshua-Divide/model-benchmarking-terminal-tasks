# harbor-task market-data-sequence-gap-auditor
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY marketseq/ /workspace/marketseq/

RUN mkdir -p /logs/verifier
