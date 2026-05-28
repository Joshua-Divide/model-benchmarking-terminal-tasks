# harbor-task clinical-protocol-dependency-checker
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY protocoldep/ /workspace/protocoldep/

RUN mkdir -p /logs/verifier
