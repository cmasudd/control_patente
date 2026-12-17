#!/bin/bash
set -eu
cd "$(dirname "$0")"
(cd modelos/npu/yolov8n && sha256sum -c SHA256SUMS)
if [ -z "${PYTHON:-}" ]; then PYTHON=python3; if [ -x .venv/bin/python ]; then PYTHON=.venv/bin/python; fi; fi
exec "$PYTHON" scripts/probar_webcam.py yolov8n --npu "$@"
