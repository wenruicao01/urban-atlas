"""Run the Phase 1 preview with the existing dashboard and real local data."""

from sqlalchemy import create_engine

from src import dashboard


if __name__ == "__main__":
    assets = {
        "overview-preview.css": "text/css; charset=utf-8",
        "overview-preview.js": "text/javascript; charset=utf-8",
        "vendor/inter/InterVariable.woff2": "font/woff2",
        "vendor/lucide/icons.svg": "image/svg+xml",
    }
    for filename, content_type in assets.items():
        dashboard.STATIC_ASSETS["/" + filename] = (filename, content_type)
    engine = create_engine(dashboard.DEFAULT_DATABASE_URL, pool_pre_ping=True)
    try:
        with dashboard.DashboardServer(("127.0.0.1", 8504), engine, "dbt_dev") as server:
            print("Map-first preview: http://127.0.0.1:8504", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()
