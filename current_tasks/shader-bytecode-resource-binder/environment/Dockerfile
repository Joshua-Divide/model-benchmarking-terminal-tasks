# harbor-task shader-bytecode-resource-binder
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY shaderbind/ /workspace/shaderbind/

RUN mkdir -p /logs/verifier
