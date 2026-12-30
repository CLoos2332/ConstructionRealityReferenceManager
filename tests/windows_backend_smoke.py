"""Disposable Windows CI backend smoke: no real user directories or network downloads."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]

def test_backend():
    with tempfile.TemporaryDirectory(prefix="crrm-windows-acceptance-") as tmp:
        library = Path(tmp) / "Research Library"
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        log_path = Path(tmp) / "backend.log"
        process = None
        try:
            with log_path.open("wb") as log:
                process = subprocess.Popen(
                    [sys.executable, "-u", str(ROOT / "run.py"),
                     "--no-browser", "--port", str(port), "--data-dir", str(library)],
                    cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                    stderr=subprocess.STDOUT, env={**os.environ, "CRRM_VERBOSE": "0"},
                )
                deadline = time.monotonic() + 35
                failure = None
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise AssertionError(f"Backend exited early: {process.returncode}")
                    try:
                        with urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as reply:
                            data = json.load(reply)
                        assert data["ok"] is True
                        assert Path(data["data_dir"]).resolve() == library.resolve()
                        assert isinstance(data["version"], str) and data["version"]
                        with urlopen(f"http://127.0.0.1:{port}/app.js", timeout=2) as reply:
                            assert reply.status == 200 and len(reply.read(1024)) > 0
                        assert library.exists()
                        print("PASS: disposable Windows backend launched, served API+UI, and used only the test library")
                        return
                    except (OSError, ValueError, KeyError, AssertionError) as exc:
                        failure = exc
                        time.sleep(.4)
                raise AssertionError(f"Backend did not become healthy: {failure}")
        except Exception:
            if log_path.exists():
                print(log_path.read_text(encoding="utf-8", errors="replace")[-3000:], file=sys.stderr)
            raise
        finally:
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)

if __name__ == "__main__":
    test_backend()
