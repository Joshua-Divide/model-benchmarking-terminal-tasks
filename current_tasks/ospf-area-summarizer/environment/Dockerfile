# harbor-task ospf-area-summarizer
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY ospfsum/ /workspace/ospfsum/

RUN mkdir -p /logs/verifier
