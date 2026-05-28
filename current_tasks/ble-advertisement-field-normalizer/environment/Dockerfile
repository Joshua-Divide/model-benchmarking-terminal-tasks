# harbor-task ble-advertisement-field-normalizer
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY blenorm/ /workspace/blenorm/

RUN mkdir -p /logs/verifier
