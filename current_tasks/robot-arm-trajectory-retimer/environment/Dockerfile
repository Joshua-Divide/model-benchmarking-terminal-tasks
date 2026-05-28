# harbor-task robot-arm-trajectory-retimer
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY robotretime/ /workspace/robotretime/

RUN mkdir -p /logs/verifier
