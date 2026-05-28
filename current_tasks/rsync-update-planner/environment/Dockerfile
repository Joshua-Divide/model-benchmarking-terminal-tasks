# harbor-task rsync-update-planner
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY rsyncplan/ /workspace/rsyncplan/

RUN mkdir -p /logs/verifier
