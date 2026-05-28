# harbor-task raft-log-snapshot-installer
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY raftsnap/ /workspace/raftsnap/

RUN mkdir -p /logs/verifier
