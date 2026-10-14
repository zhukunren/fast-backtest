ARG BASE_IMAGE=python:3.12-slim@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1
FROM ${BASE_IMAGE}
RUN pip install --no-cache-dir numpy==2.4.6 pandas==2.3.1 python-dateutil==2.9.0.post0 pytz==2025.2 tzdata==2025.2 six==1.16.0
WORKDIR /opt/strategy
COPY __init__.py protocol.py public_api.py public_graph.py public_timing.py frame_codec.py target_context.py worker.py /opt/strategy/strategy_isolation/
USER 65534:65534
ENV PYTHONPATH=/opt/strategy PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
ENTRYPOINT ["python", "-m", "strategy_isolation.worker"]
