# harbor-task json-schema-compat-differ
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY schemacompat/ /workspace/schemacompat/

RUN mkdir -p /logs/verifier
