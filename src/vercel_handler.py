"""Vercel serverless entrypoint for the Urban Atlas dashboard.

Vercel runs each file under ``api/`` as a Python function whose ``handler``
class subclasses ``BaseHTTPRequestHandler``. The route files there import
this handler, which reuses the exact routing, headers, and payloads of the
local/Render server in :mod:`dashboard`, serving the checked-in CSV
snapshot (no hosted database).
"""

from __future__ import annotations

import logging
from http.server import BaseHTTPRequestHandler
from types import SimpleNamespace

if __package__:
    from .area_locations import load_area_locations
    from .dashboard import DashboardHandler
    from .nearby import PublicPlaces
else:
    from area_locations import load_area_locations
    from dashboard import DashboardHandler
    from nearby import PublicPlaces


logging.basicConfig(level=logging.INFO, format="%(message)s")

# DashboardHandler reads its state from ``self.server`` (the local
# ThreadingHTTPServer). On Vercel there is no long-lived server object, so
# the same attributes live in this module-level namespace, built once per
# warm function instance.
_STATE = SimpleNamespace(
    engine=None,  # CSV snapshot mode; see dashboard.get_dashboard_data_from_csv
    schema="dbt_dev",
    places=PublicPlaces(),
    area_locations=load_area_locations(),
)


class handler(DashboardHandler):
    """Serve one dashboard request per Vercel function invocation."""

    def handle(self):
        self.server = _STATE
        BaseHTTPRequestHandler.handle(self)
