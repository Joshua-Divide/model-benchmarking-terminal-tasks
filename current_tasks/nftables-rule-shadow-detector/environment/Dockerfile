# harbor-task nftables-rule-shadow-detector
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY nftshadow/ /workspace/nftshadow/

RUN mkdir -p /logs/verifier
