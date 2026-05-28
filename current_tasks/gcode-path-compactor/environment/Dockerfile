# harbor-task gcode-path-compactor
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY gcodec/ /workspace/gcodec/

RUN mkdir -p /logs/verifier
