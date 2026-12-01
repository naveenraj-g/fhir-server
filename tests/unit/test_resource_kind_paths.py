"""Every search result's `entry.fullUrl` is built from the path the resource registers with the
search engine (`ResourceKind.path`), so it has to be the prefix its router really serves:
otherwise following the link is a 404."""

import importlib

import pytest

import app.main  # noqa: F401 - loads the application in the order it needs
from app.fhir.search.execute import kind_of
from app.repository._search_targets import MODELED
from app.routers import discover_routers

_ROUTES = {
    name: router.prefix.strip("/") for name, router in discover_routers().items()
}


@pytest.mark.parametrize("resource_type", sorted(MODELED))
def test_full_url_path_is_the_router_prefix(resource_type):
    *_, module, factory = MODELED[resource_type]
    # building the registry is what registers the resource's kind
    getattr(importlib.import_module(module), factory)()
    # app.repository.<resource>.search -> the router package of the same name
    route = _ROUTES[module.split(".")[-2]]
    assert kind_of(resource_type).path == route
