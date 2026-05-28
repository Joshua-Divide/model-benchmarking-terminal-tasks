# harbor-task unicode-collation-tailor
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace
COPY ucollate/ /workspace/ucollate/
RUN mkdir -p /logs/verifier
