# harbor-task power-grid-outage-crew-scheduler
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY gridsched/ /workspace/gridsched/

RUN mkdir -p /logs/verifier
