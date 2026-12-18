# SPDX-License-Identifier: GPL-3.0-only
import json
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from control_patente import panel


class PruebaPanel(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.dir = Path(carpeta.name)
        self.enterContext(patch.object(panel, "DIR", self.dir))
        self.server = panel.ThreadingHTTPServer(("127.0.0.1", 0), panel.Panel)
        self.server.usuario = "uno@example.org"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def consultar(self, ruta, usuario="uno@example.org"):
        conexion = HTTPConnection(*self.server.server_address, timeout=3)
        try:
            conexion.request("GET", ruta, headers={"Tailscale-User-Login": usuario})
            r = conexion.getresponse()
            return r.status, r.read()
        finally:
            conexion.close()

    def test_acceso(self):
        for ruta in ("/", "/estado", "/camara.jpg", "/video.mjpg"):
            self.assertEqual(self.consultar(ruta, "otro@example.org")[0], 403)
        self.assertEqual(self.consultar("/estado.json")[0], 404)

    def test_estado(self):
        self.assertFalse(json.loads(self.consultar("/estado")[1])["activo"])
        (self.dir / "miniatura.jpg").write_bytes(b"imagen")
        for edad, activo in [(0, True), (20, False)]:
            datos = dict(t=time.time()-edad, cada=5, entra=4, sale=2, fps=18,
                         desde="12:00", ultimo={"patente": "privada"},
                         clases={"auto": [3, 2], "moto": [1, 0], "bus": [0, 0], "camion": [0, 0]})
            (self.dir / "estado.json").write_text(json.dumps(datos))
            e = json.loads(self.consultar("/estado")[1])
            self.assertEqual(e["activo"], activo)
            self.assertNotIn("ultimo", e)
            self.assertEqual(e["clases"]["auto"], [3, 2])
            self.assertEqual(self.consultar("/camara.jpg")[0], 200 if activo else 404)

    def test_publico_solo_esquema(self):
        from control_patente.panel_publico import Publico
        self.server.RequestHandlerClass = Publico
        datos = dict(t=time.time(), entra=1, sale=0, desde="12:00", fps=20,
                     linea=[0, 0, 1, 1], vehiculos=[], patente="privada", clases={"camion": [1, 0]})
        (self.dir / "mapa.json").write_text(json.dumps(datos))
        (self.dir / "miniatura.jpg").write_bytes(b"imagen")
        for ruta in ("/video.mjpg", "/camara.jpg", "/mapa.json", "/estado.json"):
            self.assertEqual(self.consultar(ruta)[0], 404)
        e = json.loads(self.consultar("/estado")[1])
        self.assertTrue(e["activo"])
        self.assertNotIn("patente", e)
        self.assertEqual(e["clases"], {"camion": [1, 0]})

    def test_directo_publico(self):
        from control_patente.panel_publico import Directo
        self.server.RequestHandlerClass = Directo
        datos = dict(t=time.time(), cada=5, entra=2, sale=1, desde="12:00", fps=20,
                     ultimo={"patente": "privada"})
        (self.dir / "estado.json").write_text(json.dumps(datos))
        (self.dir / "miniatura.jpg").write_bytes(b"imagen")
        self.assertEqual(self.consultar("/")[0], 200)
        self.assertNotIn("ultimo", json.loads(self.consultar("/estado")[1]))
        for ruta in ("/camara.jpg", "/estado.json", "/conteo.db", "/csv", "/capturas"):
            self.assertEqual(self.consultar(ruta)[0], 403)
        with patch.object(Directo, "video", lambda s: s.responder("video/test", b"ok")):
            self.assertEqual(self.consultar("/video.mjpg?t=1"), (200, b"ok"))

    def test_flujo_ahorro_sin_credenciales(self):
        from control_patente.panel_publico import Directo
        self.server.RequestHandlerClass = Directo
        (self.dir / "estado.json").write_text(json.dumps(dict(
            t=time.time(), cada=5, entra=1, sale=0, desde="12:00", fps=20)))
        (self.dir / "miniatura.jpg").write_bytes(b"jpeg")
        conexion = HTTPConnection(*self.server.server_address, timeout=3)
        try:
            conexion.request("GET", "/video.mjpg?modo=ahorro")
            r = conexion.getresponse()
            self.assertEqual(r.status, 200)
            self.assertIn("multipart/x-mixed-replace", r.getheader("Content-Type"))
            self.assertEqual(r.readline(), b"--cuadro\r\n")
            self.assertEqual(r.readline(), b"Content-Type: image/jpeg\r\n")
            self.assertEqual(r.readline(), b"Content-Length: 4\r\n")
            self.assertEqual(r.read(6), b"\r\njpeg")
            self.assertTrue((self.dir / "demanda-video").exists())
        finally:
            conexion.close()
