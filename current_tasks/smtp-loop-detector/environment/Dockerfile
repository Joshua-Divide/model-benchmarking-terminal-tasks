# harbor-task smtp-loop-detector
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY smtploop/ /workspace/smtploop/

RUN mkdir -p /logs/verifier
