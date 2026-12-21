"""Engine catalog: engines and LLMs described by YAML manifests (fork plan K1–K5).

See ``docs/fork/plans/engine-catalog.md``. :func:`install` runs from
``xelto.install`` in every mode: it registers the manifests' engines into
upstream's tables and adds the catalog routes.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("omnivoice.xelto.engine_catalog")


def install(app=None) -> None:
    from xelto.engine_catalog.registry import register_all

    try:
        state = register_all()
    except Exception:  # noqa: BLE001 — the catalog must never stop the app from starting
        logger.exception("engine catalog could not be loaded")
        return
    if state.entries:
        logger.info("engine catalog: %d engine(s) from manifests", len(state.entries))
    if app is not None:
        from xelto.engine_catalog.router import ROUTE_PREFIX, router

        paths = {getattr(route, "path", "") for route in app.router.routes}
        if not any(path.startswith(ROUTE_PREFIX) for path in paths):
            app.include_router(router)


__all__ = ["install"]
