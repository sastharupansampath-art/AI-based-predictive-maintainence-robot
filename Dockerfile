FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
WORKDIR /opt/robot
COPY --chown=10001:10001 . .
RUN --mount=type=secret,id=ca,target=/run/secrets/ca.pem if [ -r /run/secrets/ca.pem ]; then export PIP_CERT=/run/secrets/ca.pem; fi; mkdir /data && chown 10001:10001 /data && python -m pip install --no-cache-dir -c deploy/constraints.txt -e '.[postgres]'
ENV PM_BIND=0.0.0.0 PM_DB=/data/robot.db PM_HOST=broker PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
CMD ["python","apps/api.py"]
