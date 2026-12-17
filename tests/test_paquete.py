import hashlib
import unittest
from pathlib import Path
from scripts.empaquetar_orangepi import archivos, ROOT, MODELS


class Paquete(unittest.TestCase):
    def test_archivos(self):
        for name in archivos():
            self.assertTrue((ROOT / name).is_file(), name)
            self.assertNotIn(Path(name).parts[0], ("data", "pruebas"))

    def test_integridad(self):
        base = ROOT / "modelos"
        for folder in [base] + [base / "npu" / name for name in MODELS]:
            for line in (folder / "SHA256SUMS").read_text().splitlines():
                digest, name = line.split()
                self.assertEqual(hashlib.sha256((folder / name).read_bytes()).hexdigest(), digest, name)
