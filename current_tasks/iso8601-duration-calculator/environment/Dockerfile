# harbor-task iso8601-duration-calculator
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY isodur/ /workspace/isodur/

RUN mkdir -p /logs/verifier
