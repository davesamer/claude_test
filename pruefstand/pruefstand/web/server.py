"""Kleiner HTTP-Server fuer die Prüfstand-Oberflaeche.

Nur Standardbibliothek. Start:

    python3 -m pruefstand.web.server --port 8000

Die Oberflaeche spricht drei JSON-Endpunkte:
    POST /api/check      Story 1  kostenloser Widerspruchs-Check
    POST /api/verify     Story 2  Korrektheit gegen die eigenen Eckdaten
    GET  /api/platform   Story 3  Fehlerreport fuer einen Agentenbetreiber
    GET  /api/meta       Konfiguration, Formularfelder, Beispielbetriebe
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import api

STATIC = Path(__file__).resolve().parent / "static"
MAX_BODY = 256 * 1024


class Handler(BaseHTTPRequestHandler):
    engine: api.Engine
    server_version = "Pruefstand"

    # --- Hilfen ---------------------------------------------------------
    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload: dict) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json(status, {"error": message})

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > MAX_BODY:
            raise api.ApiError("Anfrage zu groß", 413)
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise api.ApiError("ungültiges JSON") from None

    def log_message(self, fmt: str, *args) -> None:
        print(f"  {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}")

    # --- Routen ---------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        try:
            if url.path == "/api/meta":
                return self._json(200, {
                    **api.form_schema(),
                    "simulated": self.engine.simulated,
                    "platforms": self.engine.platform_names,
                    "examples": [{"id": p.id, "name": p.name, "region": p.region}
                                 for p in self.engine.profiles],
                })
            if url.path == "/api/platform":
                q = parse_qs(url.query)
                name = (q.get("name") or [""])[0]
                reps = int((q.get("repetitions") or ["3"])[0])
                return self._json(200, api.platform_report(
                    self.engine, name, repetitions=max(1, min(reps, 10))))
            return self._static(url.path)
        except api.ApiError as exc:
            return self._error(exc.status, str(exc))
        except Exception as exc:  # pragma: no cover
            return self._error(500, f"{type(exc).__name__}: {exc}")

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_POST(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        try:
            data = self._body()
            if url.path == "/api/check":
                return self._json(200, api.check(
                    self.engine, data.get("name", ""), data.get("region", ""),
                    repetitions=max(1, min(int(data.get("repetitions", 1)), 5))))
            if url.path == "/api/verify":
                return self._json(200, api.verify(
                    self.engine, data,
                    repetitions=max(1, min(int(data.get("repetitions", 3)), 10))))
            return self._error(404, "unbekannter Endpunkt")
        except api.ApiError as exc:
            return self._error(exc.status, str(exc))
        except Exception as exc:  # pragma: no cover
            return self._error(500, f"{type(exc).__name__}: {exc}")

    # --- Statische Dateien ----------------------------------------------
    def _static(self, path: str) -> None:
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (STATIC / rel).resolve()
        if not str(target).startswith(str(STATIC.resolve())) or not target.is_file():
            return self._error(404, "nicht gefunden")
        ctype, _ = mimetypes.guess_type(target.name)
        if ctype and ctype.startswith("text/"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype or "application/octet-stream")


def serve(port: int, profiles: Path, config: Path) -> None:
    Handler.engine = api.Engine(profiles, config)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    mode = ("simulierte Agenten (Demo-Modus)" if Handler.engine.simulated
            else "echte Plattformen")
    print(f"Prüfstand läuft auf http://127.0.0.1:{port}")
    print(f"  Modus:       {mode}")
    print(f"  Plattformen: {', '.join(Handler.engine.platform_names)}")
    print(f"  Betriebe:    {len(Handler.engine.profiles)}")
    print("  Beenden mit Strg+C")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbeendet")
    finally:
        httpd.server_close()


def main() -> None:
    ap = argparse.ArgumentParser(description="Prüfstand-Weboberfläche")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--profiles", default="data/profiles")
    ap.add_argument("--config", default="config/providers.json")
    args = ap.parse_args()
    serve(args.port, Path(args.profiles), Path(args.config))


if __name__ == "__main__":
    main()
