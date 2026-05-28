# harbor-task kerberos-ticket-auditor
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY krbcheck/ /workspace/krbcheck/

RUN mkdir -p /logs/verifier
