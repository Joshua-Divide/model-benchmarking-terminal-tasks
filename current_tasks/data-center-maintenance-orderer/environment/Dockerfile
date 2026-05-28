# harbor-task data-center-maintenance-orderer
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY maintorder/ /workspace/maintorder/

RUN mkdir -p /logs/verifier
