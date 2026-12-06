"""`routes.enabled: [all]` mounts every router (used by the production compose)."""

from fastapi import FastAPI

from app.core.config import settings
from app.main import mount_routers
from app.routers import discover_routers


def test_all_mounts_every_resource_router(monkeypatch):
    monkeypatch.setattr(settings.routes, "enabled", ["all"])
    app = FastAPI()
    mount_routers(app)
    paths = {route.path for route in app.routes}
    # One path per discovered router prefix, plus the two own-prefix routers.
    for name, router in discover_routers().items():
        assert any(p.startswith(f"/api/fhir/v1{router.prefix}") for p in paths), name
    assert any(p.startswith("/api/v1/terminology") for p in paths)
    assert any(p == "/api/v1/validate" or p.startswith("/api/v1/validate") for p in paths)
