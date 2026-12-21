# SPDX-License-Identifier: GPL-3.0-only
"""Lecturas del equipo compartidas por el contador y el panel."""
import math
import shutil
from pathlib import Path


def temperatura():
    valores = []
    for zona in Path("/sys/class/thermal").glob("thermal_zone*"):
        try:
            if (zona / "type").read_text().startswith("cpu"):
                valores.append(int((zona / "temp").read_text()) / 1000)
        except (OSError, ValueError):
            continue
    return round(max(valores), 1) if valores else None


def resumen_sistema(ruta):
    cpu = temperatura()
    dato = f"{cpu:.1f} C" if cpu is not None else "-- C"
    try:
        _, usado, libre = shutil.disk_usage(ruta)
        # Como df, excluir el espacio reservado para el administrador.
        porcentaje = math.ceil(100 * usado / (usado + libre))
        disco = f"{porcentaje}%   {libre / 2**30:.1f} GiB libres"
    except (OSError, ZeroDivisionError):
        disco = "--"
    return f"CPU {dato}   Disco {disco}"
