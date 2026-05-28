# harbor-task feature-targeting-expression-evaluator
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY targetexpr/ /workspace/targetexpr/

RUN mkdir -p /logs/verifier
