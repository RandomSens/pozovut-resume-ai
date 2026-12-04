from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import auth, billing, feed, guest, me, tailor
from app.logging import log, setup_logging
from app.services.errors import ServiceError

setup_logging()
app = FastAPI(title="Позовут API", docs_url="/api/docs", openapi_url="/api/openapi.json")
for r in (auth.router, me.router, tailor.router, billing.router, guest.router, feed.router):
    app.include_router(r)


@app.exception_handler(ServiceError)
async def service_error(_: Request, e: ServiceError):
    return JSONResponse({"detail": e.message}, status_code=e.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, e: RequestValidationError):
    return JSONResponse({"detail": "Проверьте введённые данные."}, status_code=422)


@app.exception_handler(Exception)
async def unhandled(request: Request, e: Exception):
    log.exception("unhandled", path=request.url.path)
    return JSONResponse({"detail": "Что-то пошло не так. Попробуйте ещё раз."}, status_code=500)


@app.get("/api/health")
async def health():
    return {"ok": True}
