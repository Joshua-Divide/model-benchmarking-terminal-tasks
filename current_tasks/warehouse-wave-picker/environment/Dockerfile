# harbor-task warehouse-wave-picker
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY wavepicker/ /workspace/wavepicker/

RUN mkdir -p /logs/verifier
