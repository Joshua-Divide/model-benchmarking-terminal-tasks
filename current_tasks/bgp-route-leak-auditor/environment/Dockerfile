# harbor-task bgp-route-leak-auditor
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY bgpaudit/ /workspace/bgpaudit/

RUN mkdir -p /logs/verifier
