from __future__ import annotations

import asyncio
import contextlib
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional

from fastapi import (
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response

from db import Database
from models import (
    ApprovalRequest,
    ApprovalResponse,
    ControlRequest,
    ControlResponse,
    Task,
    TaskDetailResponse,
)
from pdf_report import build_task_pdf_report
from scenario import SCREENSHOTS_DIR, UPLOADS_DIR, TaskManager, ensure_storage_dirs

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/jpg",
}
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def create_app(db_path: Optional[str] = None) -> FastAPI:
    ensure_storage_dirs()
    database = Database(db_path=db_path)
    manager = TaskManager(database)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        for rt in list(manager.runtimes.values()):
            if rt.bg_task and not rt.bg_task.done():
                rt.bg_task.cancel()
        database.close()

    app = FastAPI(title="TRIDENT Mock API", version="0.1.0", lifespan=lifespan)
    app.state.db = database
    app.state.manager = manager

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/tasks", response_model=Task, status_code=201)
    async def create_task(
        grievance: str = Form(...),
        invoice: Optional[UploadFile] = File(None),
    ) -> Task:
        cleaned_grievance = grievance.strip()
        if len(cleaned_grievance) < 20:
            raise HTTPException(
                status_code=400,
                detail="Grievance description must be at least 20 characters.",
            )

        task_id = str(uuid.uuid4())
        invoice_file_id: Optional[str] = None

        if invoice is not None and invoice.filename:
            ext = Path(invoice.filename).suffix.lower()
            content_type = (invoice.content_type or "").lower().strip()

            if ext not in ALLOWED_EXTENSIONS:
                raise HTTPException(
                    status_code=400,
                    detail="Unsupported file extension. Only PDF, PNG, or JPG files are allowed.",
                )
            if content_type not in ALLOWED_MIME_TYPES:
                raise HTTPException(
                    status_code=400,
                    detail="Unsupported MIME type. Only PDF, PNG, or JPG files are allowed.",
                )

            raw_bytes = await invoice.read(MAX_UPLOAD_BYTES + 1)
            if len(raw_bytes) == 0:
                raise HTTPException(
                    status_code=400,
                    detail="Uploaded invoice file is empty.",
                )
            if len(raw_bytes) > MAX_UPLOAD_BYTES:
                raise HTTPException(
                    status_code=400,
                    detail="Invoice file exceeds the 5 MB maximum size limit.",
                )

            ensure_storage_dirs()
            stored_filename = f"{uuid.uuid4().hex}{ext}"
            stored_path = UPLOADS_DIR / stored_filename
            stored_path.write_bytes(raw_bytes)

            invoice_file_id = f"inv_{uuid.uuid4().hex[:10]}{ext}"
            database.record_upload(
                file_id=invoice_file_id,
                task_id=task_id,
                safe_display_name=invoice_file_id,
                content_type=content_type,
                size_bytes=len(raw_bytes),
                stored_filename=stored_filename,
            )

        task = database.create_task(
            task_id=task_id,
            grievance=cleaned_grievance,
            invoice_file_id=invoice_file_id,
        )
        await manager.emit(
            task_id,
            "WEB",
            "status_changed",
            {"status": "CREATED", "message": "Task created and queued for RESOLVE."},
        )
        manager.start_scenario(task)
        refreshed = database.get_task(task_id)
        return refreshed or task

    @app.get("/tasks", response_model=List[Task])
    async def list_tasks() -> List[Task]:
        return database.list_tasks()

    @app.get("/tasks/{task_id}", response_model=TaskDetailResponse)
    async def get_task(task_id: str) -> TaskDetailResponse:
        task = database.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found.")
        events = database.get_events(task_id, after_seq=0)
        return TaskDetailResponse(task=task, events=events)

    @app.websocket("/tasks/{task_id}/events")
    async def task_events_ws(
        websocket: WebSocket,
        task_id: str,
        after_seq: int = Query(0, ge=0),
    ) -> None:
        task = database.get_task(task_id)
        if not task:
            await websocket.close(code=4404)
            return

        await websocket.accept()
        queue = await manager.subscribe(task_id)
        last_sent_seq = after_seq

        try:
            # Replay missed historical events
            past_events = database.get_events(task_id, after_seq=after_seq)
            for evt in past_events:
                await websocket.send_json(evt.model_dump())
                if evt.seq > last_sent_seq:
                    last_sent_seq = evt.seq

            # Stream live events while watching for client disconnect
            while True:
                recv_task = asyncio.create_task(websocket.receive_text())
                queue_task = asyncio.create_task(queue.get())
                done, pending = await asyncio.wait(
                    {recv_task, queue_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )

                if recv_task in done:
                    queue_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await queue_task
                    try:
                        recv_task.result()
                    except WebSocketDisconnect:
                        break
                    except Exception:
                        break
                else:
                    recv_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await recv_task
                    evt = queue_task.result()
                    if evt.seq > last_sent_seq:
                        await websocket.send_json(evt.model_dump())
                        last_sent_seq = evt.seq
        except WebSocketDisconnect:
            pass
        finally:
            await manager.unsubscribe(task_id, queue)

    @app.post("/tasks/{task_id}/approval", response_model=ApprovalResponse)
    async def submit_approval(task_id: str, body: ApprovalRequest) -> ApprovalResponse:
        status_code, message = await manager.handle_approval(
            task_id, body.approval_id, body.decision
        )
        if status_code != 200:
            raise HTTPException(status_code=status_code, detail=message)
        return ApprovalResponse(
            task_id=task_id,
            approval_id=body.approval_id,
            decision=body.decision,
            accepted=True,
        )

    @app.post("/tasks/{task_id}/control", response_model=ControlResponse)
    async def control_task(task_id: str, body: ControlRequest) -> ControlResponse:
        task = database.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found.")

        if body.action == "pause":
            ok, msg = await manager.pause_task(task_id)
        elif body.action == "resume":
            ok, msg = await manager.resume_task(task_id)
        else:
            ok, msg = await manager.kill_task(task_id)

        if not ok:
            raise HTTPException(status_code=409, detail=msg)
        return ControlResponse(task_id=task_id, action=body.action, accepted=True)

    @app.get("/tasks/{task_id}/report")
    async def get_report(task_id: str) -> dict:
        report = database.build_redacted_report(task_id)
        if report is None:
            raise HTTPException(status_code=404, detail="Task not found.")
        return report

    @app.get("/tasks/{task_id}/report.pdf")
    async def get_report_pdf(task_id: str) -> Response:
        report = database.build_redacted_report(task_id)
        if report is None:
            raise HTTPException(status_code=404, detail="Task not found.")
        pdf_bytes = build_task_pdf_report(report, SCREENSHOTS_DIR)
        short_id = task_id[:8]
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="trident-report-{short_id}.pdf"'
            },
        )

    @app.get("/files/screenshots/{screenshot_id}")
    async def get_screenshot(screenshot_id: str) -> FileResponse:
        if not SAFE_ID_RE.match(screenshot_id):
            raise HTTPException(status_code=400, detail="Invalid screenshot ID.")
        file_path = (SCREENSHOTS_DIR / f"{screenshot_id}.png").resolve()
        if not file_path.is_file() or file_path.parent != SCREENSHOTS_DIR.resolve():
            raise HTTPException(status_code=404, detail="Screenshot not found.")
        return FileResponse(file_path, media_type="image/png")

    return app


app = create_app()
