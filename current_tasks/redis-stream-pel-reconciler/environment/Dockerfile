# harbor-task redis-stream-pel-reconciler
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY redispel/ /workspace/redispel/

RUN mkdir -p /logs/verifier
