# harbor-task x509-chain-validator
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY certchain/ /workspace/certchain/

RUN mkdir -p /logs/verifier
