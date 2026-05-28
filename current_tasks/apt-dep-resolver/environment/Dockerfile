# harbor-task apt-dep-resolver
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY aptdep/ /workspace/aptdep/

RUN mkdir -p /logs/verifier
