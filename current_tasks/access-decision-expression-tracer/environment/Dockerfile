# harbor-task access-decision-expression-tracer
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY accessexpr/ /workspace/accessexpr/

RUN mkdir -p /logs/verifier
