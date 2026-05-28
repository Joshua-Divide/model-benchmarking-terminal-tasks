# harbor-task backup-manifest-inclusion-verifier
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY backupincl/ /workspace/backupincl/

RUN mkdir -p /logs/verifier
