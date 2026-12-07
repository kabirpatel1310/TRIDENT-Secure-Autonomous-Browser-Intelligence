"""FastAPI binding for the dashboard-facing v1 endpoints. Mount router into the shared backend."""
import threading

from fastapi import APIRouter, BackgroundTasks, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from ..contracts import AnswerRequest, ContractError, TaskCreated, TaskCreateRequest, TaskEvent, TaskSnapshot
from .service import ResolveService


def build_router(service: ResolveService, autorun: bool = True) -> APIRouter:
    r = APIRouter(prefix="/v1")

    @r.post("/tasks", response_model=TaskCreated)
    def create(req: TaskCreateRequest, bg: BackgroundTasks):
        created = service.create_task(req)
        if autorun:
            bg.add_task(service.run, created.task_id)
        return created

    @r.put("/tasks/{task_id}/answers/{question_id}", response_model=TaskSnapshot)
    def answer(task_id: str, question_id: str, req: AnswerRequest, bg: BackgroundTasks):
        snap = service.answer(task_id, question_id, req)
        if autorun:
            bg.add_task(service.run, task_id)
        return snap

    @r.get("/tasks/{task_id}", response_model=TaskSnapshot)
    def snapshot(task_id: str):
        return service.snapshot(task_id)

    @r.get("/tasks/{task_id}/events", response_model=list[TaskEvent])
    def events(task_id: str, after: int = 0):
        return service.events(task_id, after)

    return r


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(ContractError)
    async def _contract(_: Request, exc: ContractError):
        return JSONResponse(status_code=exc.http_status, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, __: RequestValidationError):
        # Redacted on purpose: never echo submitted values.
        return JSONResponse(status_code=422, content={"code": "invalid_message", "message": "Request failed validation"})


def build_app(service: ResolveService, autorun: bool = True, supervise: bool = False) -> FastAPI:
    app = FastAPI(title="RESOLVE")
    install_handlers(app)
    app.include_router(build_router(service, autorun))
    if supervise:
        def loop():
            import time
            while True:
                service.resume_pending()
                time.sleep(3)
        threading.Thread(target=loop, daemon=True).start()
    return app
