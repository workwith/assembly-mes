from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.modules.assembly.api import router as assembly_router
from app.modules.bom.api import router as bom_router
from app.modules.identity.api import router
from app.modules.identity.security import Db
from app.modules.routing.api import router as routing_router
from app.modules.production.api import router as production_router
from app.modules.production.workbench import router as workbench_router
from app.modules.warehouse.picking import router as picking_router
from app.modules.warehouse.inventory import router as inventory_router
from app.modules.warehouse.api import router as warehouse_router

app = FastAPI(
    title="Assembly MES", version="0.1.0", docs_url="/api/v1/docs",
    openapi_url="/api/v1/openapi.json", redoc_url=None,
)
app.include_router(router, prefix="/api/v1")
app.include_router(bom_router, prefix="/api/v1")
app.include_router(routing_router, prefix="/api/v1")
app.include_router(production_router, prefix="/api/v1")
app.include_router(workbench_router, prefix="/api/v1")
app.include_router(assembly_router, prefix="/api/v1")
app.include_router(warehouse_router, prefix="/api/v1")
app.include_router(inventory_router, prefix="/api/v1")
app.include_router(picking_router, prefix="/api/v1")


@app.middleware("http")
async def api_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    errors = [{"path": error["loc"], "type": error["type"]} for error in exc.errors()]
    return JSONResponse({"detail": {"code": "VALIDATION_ERROR", "fields": errors}}, status_code=422)


@app.get("/api/v1/health")
def health(db: Db):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
