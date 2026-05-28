# harbor-task emergency-dispatch-coverage-planner
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY dispatchcover/ /workspace/dispatchcover/

RUN mkdir -p /logs/verifier
