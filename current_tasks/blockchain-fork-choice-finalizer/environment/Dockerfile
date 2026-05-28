# harbor-task blockchain-fork-choice-finalizer
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY forkfinal/ /workspace/forkfinal/

RUN mkdir -p /logs/verifier
