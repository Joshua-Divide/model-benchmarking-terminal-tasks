# harbor-task cmake-generator-expression-reducer
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY cmakereduce/ /workspace/cmakereduce/

RUN mkdir -p /logs/verifier
