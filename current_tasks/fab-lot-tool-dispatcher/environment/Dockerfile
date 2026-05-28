# harbor-task fab-lot-tool-dispatcher
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY fabdispatch/ /workspace/fabdispatch/

RUN mkdir -p /logs/verifier
