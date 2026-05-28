# harbor-task geotiff-tile-pyramid-indexer
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY geopyramid/ /workspace/geopyramid/

RUN mkdir -p /logs/verifier
