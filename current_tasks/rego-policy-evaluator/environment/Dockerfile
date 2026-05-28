# harbor-task rego-policy-evaluator
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY regopol/ /workspace/regopol/

RUN mkdir -p /logs/verifier
