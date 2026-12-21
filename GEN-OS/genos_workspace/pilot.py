"""Hosted closed pilot entry point. Never falls back to a browser-only profile."""

from os import environ
from pathlib import Path
from urllib.parse import urlsplit

from . import material_finder
from .__main__ import create_app
from .accounts import Accounts
from .progress import ProgressStore
from .reference import Reference
from .week_ai import selector_from_environment

DATA_MOUNT = "/data"


def create_pilot(catalog_file, data_directory, origin, login, digest, *, material_export=(), week_selector=None):
    parsed = urlsplit(origin)
    if parsed.scheme != "https":
        raise ValueError("Hosted pilot requires an HTTPS origin")
    if not data_directory.is_dir():
        raise ValueError("The pilot data directory must already be mounted")
    if not catalog_file.is_file():
        raise ValueError("The reference catalogue must be built before starting")
    reference = Reference(catalog_file)
    if not all(reference.has_source(source) for source in ("onet", "esco", "digcomp")):
        raise ValueError("The reference catalogue is incomplete")
    store = ProgressStore(data_directory / "progress.sqlite3")
    auth = Accounts(store, origin)
    auth.bootstrap_digest(login, digest)
    app = create_app(reference.onet_catalog(), store, reference, account_origin=origin, closed=True,
                     material_export=material_export, week_selector=week_selector)

    def guarded(env, respond):
        method = env.get("REQUEST_METHOD", "GET")
        if env.get("PATH_INFO") == "/healthz" and method in {"GET", "HEAD"}:
            respond("200 OK", [("Content-Type", "text/plain"), ("Content-Length", "2"),
                              ("Cache-Control", "no-store")])
            return [b"ok"] if method == "GET" else []
        if env.get("HTTP_HOST", "").lower() != parsed.netloc.lower():
            respond("404 Not Found", [("Content-Length", "0"), ("Cache-Control", "no-store")])
            return [b""]
        return app(env, respond)

    return guarded


def main():
    from waitress import serve

    # Railway sets this only for an attached volume. Never write progress to
    # the container filesystem if someone forgot to attach it.
    if environ.get("RAILWAY_VOLUME_MOUNT_PATH") != DATA_MOUNT:
        raise SystemExit("Mount a persistent Railway volume at /data before deploying")
    origin = environ.get("GENOS_PILOT_ORIGIN") or f"https://{environ.get('RAILWAY_PUBLIC_DOMAIN', '')}"
    export_path = environ.get("GENOS_PILOT_MATERIAL_INDEX")
    extras = material_finder.load_export(export_path) if export_path else ()
    app = create_pilot(Path(environ.get("GENOS_PILOT_CATALOG", "/app/reference.sqlite3")),
                       Path(DATA_MOUNT), origin, environ.get("GENOS_PILOT_LOGIN", ""),
                       environ.get("GENOS_PILOT_ACCESS_DIGEST", ""), material_export=extras,
                       week_selector=selector_from_environment(environ))
    serve(app, host="0.0.0.0", port=int(environ.get("PORT", "8080")), threads=2,
          max_request_body_size=65536, max_request_header_size=16384, channel_timeout=30)


if __name__ == "__main__":
    main()
