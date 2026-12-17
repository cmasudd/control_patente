#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Inicia el conteo de vehículos con la webcam y ventana. Log en pruebas/conteo.log
# Corre en los dos núcleos rápidos (A76: 6 y 7); los A55 (0-5) quedan para el escritorio y el espejo del LCD.
cd "$(dirname "$0")/.." || exit 1
mkdir -p pruebas
exec 9>pruebas/.camara.lock
flock -n 9 || { echo "La cámara ya está en uso por otro programa de control_patente"; exit 0; }
export DISPLAY="${DISPLAY:-:0}"
# En HDMI, mantener accesibles el escritorio y los controles de la ventana.
if grep -qsx connected /sys/class/drm/card*-HDMI-*/status; then
    set -- --ventana "$@"
fi
exec taskset -c 6,7 .venv/bin/python -u -m control_patente.conteo --fuente 0 --ancho-miniatura 640 \
     --db pruebas/conteo.db --csv pruebas/csv --capturas pruebas/capturas_conteo "$@" >> pruebas/conteo.log 2>&1
