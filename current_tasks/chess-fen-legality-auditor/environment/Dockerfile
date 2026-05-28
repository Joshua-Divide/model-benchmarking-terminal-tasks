# harbor-task chess-fen-legality-auditor
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace
COPY fenaudit/ /workspace/fenaudit/
RUN mkdir -p /logs/verifier
