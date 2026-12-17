# SPDX-License-Identifier: GPL-3.0-only
"""Panel de solo lectura detrás de Tailscale Serve."""
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DIR = Path(os.environ.get("PANEL_DIR", "/dev/shm/control_patente"))
HTML = Path(__file__).with_suffix(".html")


def temperatura():
    valores = []
    for zona in Path("/sys/class/thermal").glob("thermal_zone*"):
        try:
            if (zona / "type").read_text().startswith("cpu"):
                valores.append(int((zona / "temp").read_text()) / 1000)
        except (OSError, ValueError):
            continue
    return round(max(valores), 1) if valores else None


def resumen():
    datos = {"activo": False, "cpu": temperatura()}
    try:
        e = json.loads((DIR / "estado.json").read_text())
        edad = time.time() - e["t"]
        datos.update(t=e["t"], entra=e["entra"], sale=e["sale"], desde=e["desde"])
        if 0 <= edad <= 3 * e["cada"]:
            datos.update(activo=True, fps=e["fps"])
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return datos


class Panel(BaseHTTPRequestHandler):
    def autorizado(self):
        return self.headers.get_all("Tailscale-User-Login") == [self.server.usuario]

    def video(self):
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=cuadro")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.connection.settimeout(3)
        anterior = aviso = 0
        foto = DIR / "miniatura.jpg"
        try:
            while True:
                ahora = time.monotonic()
                if ahora >= aviso:
                    (DIR / "demanda-video").touch()
                    aviso = ahora + 1
                with foto.open("rb") as archivo:
                    marca = os.fstat(archivo.fileno()).st_mtime_ns
                    if time.time() - marca / 1e9 > 3:
                        break
                    if marca != anterior:
                        datos = archivo.read()
                        self.wfile.write(b"--cuadro\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(datos)).encode() + b"\r\n\r\n" + datos + b"\r\n")
                        anterior = marca
                time.sleep(0.04)
            self.wfile.write(b"--cuadro--\r\n")
        except OSError:
            return

    def do_GET(self):
        if not self.autorizado():
            return self.send_error(403)
        ruta = self.path.split("?")[0]
        if ruta == "/video.mjpg" and resumen()["activo"]:
            return self.video()
        if ruta == "/":
            tipo, cuerpo = "text/html; charset=utf-8", HTML.read_bytes()
        elif ruta == "/estado":
            tipo, cuerpo = "application/json", json.dumps(resumen()).encode()
        elif ruta == "/camara.jpg" and resumen()["activo"]:
            try:
                foto = DIR / "miniatura.jpg"
                if foto.stat().st_mtime < (DIR / "estado.json").stat().st_mtime - 2:
                    return self.send_error(404)
                tipo, cuerpo = "image/jpeg", foto.read_bytes()
            except OSError:
                return self.send_error(404)
        else:
            return self.send_error(404)
        self.responder(tipo, cuerpo)

    def responder(self, tipo, cuerpo):
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    usuario = os.environ["PANEL_USUARIO"].strip()
    if not usuario:
        raise SystemExit("Falta PANEL_USUARIO")
    with ThreadingHTTPServer(("127.0.0.1", 8765), Panel) as servidor:
        servidor.usuario = usuario
        servidor.serve_forever()
