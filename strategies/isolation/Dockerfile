ARG BASE_IMAGE=python:3.12-slim@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1
FROM ${BASE_IMAGE}
RUN pip install --no-cache-dir numpy==2.4.6 pandas==2.3.1 python-dateutil==2.9.0.post0 pytz==2025.2 tzdata==2025.2 six==1.16.0
WORKDIR /opt/strategy
# Build from the repository root. Explicit COPY lists keep host adapters,
# execution engines, data readers and configuration outside the worker image.
COPY strategies/isolation/__init__.py strategies/isolation/protocol.py strategies/isolation/public_api.py strategies/isolation/public_graph.py strategies/isolation/public_timing.py strategies/isolation/frame_codec.py strategies/isolation/target_context.py strategies/isolation/worker.py /opt/strategy/strategy_isolation/
COPY src/core/__init__.py src/core/array_ops.py src/core/constants.py src/core/exceptions.py /opt/strategy/core/
COPY src/core/numerics/__init__.py src/core/numerics/array_ops.py /opt/strategy/core/numerics/
COPY src/core/frames/__init__.py src/core/frames/invariants.py /opt/strategy/core/frames/
COPY src/core/panel/__init__.py src/core/panel/contracts.py /opt/strategy/core/panel/
COPY src/core/contracts/__init__.py src/core/contracts/signal_intent.py /opt/strategy/core/contracts/
COPY strategies/__init__.py strategies/base.py strategies/frame_compute.py strategies/advanced.py strategies/cross_section_contract.py strategies/cross_section_policy.py /opt/strategy/strategies/
COPY strategies/authoring/fields.py /opt/strategy/strategies/authoring/
USER 65534:65534
ENV PYTHONPATH=/opt/strategy PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
ENTRYPOINT ["python", "-m", "strategy_isolation.worker"]
