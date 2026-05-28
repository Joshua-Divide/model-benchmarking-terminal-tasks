# harbor-task hls-discontinuity-window-planner
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY hlswindow/ /workspace/hlswindow/

RUN mkdir -p /logs/verifier
