# harbor-task satellite-pass-window-planner
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY satpass/ /workspace/satpass/

RUN mkdir -p /logs/verifier
