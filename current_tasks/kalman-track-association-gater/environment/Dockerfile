# harbor-task kalman-track-association-gater
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY kalmangate/ /workspace/kalmangate/

RUN mkdir -p /logs/verifier
