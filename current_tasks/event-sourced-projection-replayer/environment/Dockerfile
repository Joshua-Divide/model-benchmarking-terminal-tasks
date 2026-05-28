# harbor-task event-sourced-projection-replayer
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY projectionlog/ /workspace/projectionlog/

RUN mkdir -p /logs/verifier
