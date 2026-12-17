#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Ejecutar dentro de ubuntu-npu:v2.0.10.2 con el proyecto en /workspace.
set -eo pipefail
cd "${PROYECTO:-/workspace}"
sdk="${SDK:-$PWD/data/NPU Sample Program/ai-sdk/ai-sdk}"
export ACUITY_PATH="${ACUITY_PATH:-$HOME/acuity-toolkit-whl-6.30.22/bin}"
test -f "$ACUITY_PATH/pegasus.py" || test -x "$ACUITY_PATH/pegasus" || {
    echo "Falta Pegasus en $ACUITY_PATH" >&2
    exit 1
}
test -d "${VIV_SDK:?Falta el entorno VIV_SDK}"
source "$sdk/scripts/pegasus_setup.sh" v3
test "$VSIMULATOR_CONFIG" = VIP9000NANODI_PLUS_PID0X1000003B
destino="$PWD/pruebas/npu"
mkdir -p "$destino"
trabajo=$(mktemp -d /tmp/yolo-a733.XXXXXXXX)
cp -r "$sdk/scripts" "$trabajo/scripts"
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2
export TF_NUM_INTRAOP_THREADS=2 TF_NUM_INTEROP_THREADS=1
compilar() (
    set -e
    nombre=$1
    cp -r "pruebas/a733/$nombre" "$trabajo/$nombre"
    cd "$trabajo"
    while read -r foto; do test -s "$nombre/$foto"; done < "$nombre/dataset.txt"
    bash "$trabajo/scripts/pegasus_import.sh" "$nombre"
    test -s "$nombre/$nombre.data"
    test -s "$nombre/${nombre}_inputmeta.yml"
    # El script de ejemplo del SDK solo usa una iteración si se omite esta opción.
    (
        cd "$nombre"
        iteraciones=$(grep -c '[^[:space:]]' dataset.txt)
        python3 "$ACUITY_PATH/pegasus.py" quantize --model "$nombre.json" \
            --model-data "$nombre.data" --device CPU --with-input-meta "${nombre}_inputmeta.yml" \
            --iterations "$iteraciones" --rebuild --model-quantize "${nombre}_uint8.quantize" \
            --quantizer asymmetric_affine --qtype uint8
    )
    test -s "$nombre/${nombre}_uint8.quantize"
    bash "$trabajo/scripts/pegasus_export_ovx_nbg.sh" "$nombre" uint8 "$VSIMULATOR_CONFIG" "$VIV_SDK"
    nb=$(find "$nombre/wksp" -name network_binary.nb -type f -size +0c -print -quit)
    test -n "$nb"
    mkdir -p "$destino/$nombre"
    cp "$nb" "$destino/$nombre/$nombre.nb"
    cp "$nombre/post.onnx" "$destino/$nombre/"
    cd "$destino/$nombre"
    sha256sum "$nombre.nb" post.onnx > SHA256SUMS
)
echo "Directorio de compilación $trabajo"
if [ "$#" -eq 0 ]; then set -- yolov8n yolo11n yolo26n; fi
fallos=0
for modelo in "$@"; do
    case "$modelo" in yolov8n|yolo11n|yolo26n) ;; *) exit 2 ;; esac
    echo "Compilando $modelo"
    set +e
    compilar "$modelo" > "$destino/$modelo.log" 2>&1
    resultado=$?
    set -e
    if [ "$resultado" -ne 0 ]; then
        tail -n 18 "$destino/$modelo.log"
        fallos=1
    else
        echo "Generado $destino/$modelo/$modelo.nb"
    fi
done
exit "$fallos"
