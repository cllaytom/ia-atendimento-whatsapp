from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.clientes.central_store import engine, migrar_schema
from app.clientes.routers.central import router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    migrar_schema(engine)
    yield


app = FastAPI(title="Central Android - pagamentos", lifespan=lifespan)
app.include_router(router)


@app.get("/health")
def health():
    return {"ok": True}
