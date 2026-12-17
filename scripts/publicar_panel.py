# SPDX-License-Identifier: GPL-3.0-only
"""Esperar la cuenta indicada antes de configurar Tailscale Serve."""
import json
import os
import pathlib
import subprocess
import time

ts = [str(pathlib.Path.home() / ".local/bin/tailscale"),
      "--socket=" + os.environ["XDG_RUNTIME_DIR"] + "/ts-panel.sock"]
while True:
    try:
        estado = json.loads(subprocess.check_output(ts + ["status", "--json"], timeout=10))
        if estado["BackendState"] == "Running":
            uid = str(estado["Self"]["UserID"])
            if estado["User"][uid]["LoginName"].lower() != os.environ["PANEL_USUARIO"].lower():
                raise SystemExit("Cuenta distinta. No se publica el panel.")
            subprocess.run(ts + ["serve", "--bg", "--http=8080", "http://127.0.0.1:8765"],
                           check=True, timeout=30)
            break
    except (subprocess.SubprocessError, KeyError, ValueError, OSError) as error:
        print(error, flush=True)
    time.sleep(15)
