# harbor-task midi-tempo-quantizer
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace
COPY midiq/ /workspace/midiq/
RUN mkdir -p /logs/verifier
