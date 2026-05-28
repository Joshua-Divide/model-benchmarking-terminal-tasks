# harbor-task css-cascade-resolver
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY csscascade/ /workspace/csscascade/

RUN mkdir -p /logs/verifier
