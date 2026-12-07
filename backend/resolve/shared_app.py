"""Composition for the team's shared FastAPI backend, using the teammates' REAL adapters. No mock fallback.

  $env:RESOLVE_AEGIS = "their_pkg.aegis:make_port"        # factory -> object implementing AegisPort
  $env:RESOLVE_SENTINEL = "their_pkg.sentinel:make_port"  # factory -> object implementing SentinelPort
  $env:RESOLVE_SENTINEL_GATE = "their_pkg.sentinel:GATE"  # optional: their inference lock (must be backend.inference.INFERENCE_GATE)
  $env:RESOLVE_EXTRA_ROUTERS = "their_pkg.aegis:router,their_pkg.sentinel:router"   # optional, mounted in the same app
  python -m uvicorn --factory backend.resolve.shared_app:create_app --port 8000

If the team already owns a main.py, call mount_resolve(app, service) there instead.
"""
import os
import threading
import time
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from .api import build_router, install_handlers
from .conformance import load_spec, run_checks
from .integration import build_integration_router
from .live_app import build_live_service
from .service import ResolveService
from .store import Store


class IntegrationConfigError(RuntimeError):
    pass


def mount_resolve(app: FastAPI, service: ResolveService, supervise: bool = True) -> None:
    install_handlers(app)
    app.include_router(build_router(service))
    app.include_router(build_integration_router(service))
    app.state.resolve_service = service
    if supervise:
        stop = threading.Event()

        def loop():
            while not stop.is_set():
                service.resume_pending()   # restart recovery + late-result polling
                stop.wait(3)

        t = threading.Thread(target=loop, daemon=True, name="resolve-supervisor")
        t.start()
        app.state.resolve_supervisor_stop = stop


def create_app(env=None, supervise: bool = True) -> FastAPI:
    env = os.environ if env is None else env
    missing = [k for k in ("RESOLVE_AEGIS", "RESOLVE_SENTINEL") if not env.get(k)]
    if missing:
        raise IntegrationConfigError(
            "Real adapters are required (no mock fallback). Missing: " + ", ".join(missing))
    aegis = load_spec(env["RESOLVE_AEGIS"])()
    sentinel = load_spec(env["RESOLVE_SENTINEL"])()
    gate = load_spec(env["RESOLVE_SENTINEL_GATE"]) if env.get("RESOLVE_SENTINEL_GATE") else None
    errors = [f for f in run_checks(aegis, sentinel, gate) if f.level == "error"]
    if errors:
        raise IntegrationConfigError("; ".join(f"{f.code}: {f.message}" for f in errors))
    store = Store(env["RESOLVE_DB"]) if env.get("RESOLVE_DB") else None   # default: data/resolve-live.db
    service = build_live_service(aegis, sentinel, store=store)
    app = FastAPI(title="TRIDENT shared backend")
    mount_resolve(app, service, supervise=supervise)
    for spec in filter(None, (s.strip() for s in env.get("RESOLVE_EXTRA_ROUTERS", "").split(","))):
        obj = load_spec(spec)
        app.include_router(obj if isinstance(obj, APIRouter) else obj())
    return app
