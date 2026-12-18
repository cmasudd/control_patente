# SPDX-License-Identifier: GPL-3.0-only
"""Servicio de lectura para Remote.It en el puerto local 8767."""
import json
import os
import time
from pathlib import Path
from http.server import ThreadingHTTPServer
from . import panel


class Publico(panel.Panel):
    def do_GET(self):
        ruta = self.path.split("?", 1)[0]
        if ruta == "/":
            return self.responder("text/html; charset=utf-8", Path(__file__).with_suffix(".html").read_bytes())
        if ruta != "/estado":
            return self.send_error(404)
        datos = {"activo": False}
        try:
            mapa = json.loads((panel.DIR / "mapa.json").read_bytes())
            datos.update({k: mapa[k] for k in ("entra", "sale", "desde", "t")}, clases=mapa.get("clases", {}))
            if 0 <= time.time() - mapa["t"] < 3:
                datos.update(activo=True, fps=mapa["fps"], linea=mapa["linea"], vehiculos=mapa["vehiculos"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.responder("application/json", json.dumps(datos).encode())


class Directo(panel.Panel):
    """Solo la vista, el resumen filtrado y la transmisión en vivo."""
    fps_max = 6

    def autorizado(self):
        return self.path.split("?", 1)[0] in {"/", "/estado", "/video.mjpg"}


if __name__ == "__main__":
    vista = Directo if os.environ.get("VIDEO_PUBLICO") == "1" else Publico
    with ThreadingHTTPServer(("127.0.0.1", 8767), vista) as servidor:
        servidor.serve_forever()
