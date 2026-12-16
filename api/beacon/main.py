import logging

from fastapi import FastAPI

from .db import Base, engine
from .plugins import load_all

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def create_app() -> FastAPI:
    mods = load_all()
    Base.metadata.create_all(engine)
    app = FastAPI(title="Beacon", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")

    @app.get("/api/healthz", tags=["core"])
    def healthz():
        return {"status": "ok"}

    for m in mods:
        if hasattr(m, "router"):
            app.include_router(m.router, prefix="/api")
        if hasattr(m, "install"):
            m.install(app)  # middleware / exception handlers
    return app


app = create_app()
