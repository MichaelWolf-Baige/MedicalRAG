"""HTTP 适配层：校验输入并委派用例；默认仅监听本机。"""
import asyncio
import os
import logging
from contextlib import asynccontextmanager
from uuid import UUID
from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from .streaming import chat_events
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Literal
from .bootstrap import build_service
from .config import ROOT, UI_REVISION

class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=8000)
    session_id: UUID | None = None
    mode: Literal["auto", "web", "local", "extractive"] = "auto"

def create_app(service=None):
    @asynccontextmanager
    async def lifespan(app):
        if app.state.service is None:
            try:
                app.state.service = await asyncio.to_thread(build_service)
            except Exception as exc:
                logging.exception("Medical RAG startup failed")
                app.state.error = str(exc)
        yield

    app = FastAPI(title="知医 Tavily Chat", version="2.2.0", lifespan=lifespan)
    app.state.service, app.state.error = service, ""
    app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")

    @app.middleware("http")
    async def refresh_browser_assets(request, call_next):
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def ready():
        if app.state.service is None:
            raise HTTPException(503, app.state.error or "知识库正在初始化，请稍后刷新。")
        return app.state.service

    @app.get("/")
    def index():
        return FileResponse(ROOT / "web/index.html")

    @app.get("/api/health")
    def health():
        s = ready()
        docs = s.store.documents()
        return {"status": "ready", "documents": len(docs), "chunks": sum(d["chunk_count"] for d in docs),
                "embedding": "optional_not_loaded" if hasattr(s, "search") and s.library is None else "BGE-small-zh-v1.5", "model": s.settings.llm_model,
                "llm_available": s.generator.available(), "retrieval": "Tavily" if hasattr(s, "search") else "BGE + BM25 / RRF",
                "local_only": not hasattr(s, "search"), "search_provider": "tavily" if hasattr(s, "search") else "none",
                "chat_backend": "tavily-local-v2" if hasattr(s, "search") else "legacy",
                "search_status": ("configured_not_verified" if s.settings.tavily_api_key else "not_configured") if hasattr(s, "search") else "disabled",
                "process_id": os.getpid(), "ui_revision": UI_REVISION, "chat_streaming": True}

    @app.get("/api/documents")
    def documents():
        return ready().store.documents()

    @app.get("/api/documents/{document_id}")
    def document(document_id: str):
        doc = ready().store.document(document_id)
        if not doc:
            raise HTTPException(404, "文档不存在。")
        return doc

    @app.post("/api/documents")
    async def upload(file: UploadFile = File(...)):
        s = ready()
        try:
            data = await file.read(s.settings.max_upload_bytes + 1)
            return await asyncio.to_thread(s.upload, file.filename or "document.txt", data)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        finally:
            await file.close()

    @app.post("/api/chat")
    def chat(body: ChatRequest, request: Request):
        if request.headers.get("sec-fetch-mode") or request.headers.get("user-agent", "").startswith("Mozilla/"):
            raise HTTPException(409, "当前窗口仍是旧版页面，会等待全文并在 120 秒超时。本次未开始生成。请使用新打开的“知医 · 实时对话”窗口，或双击 start.bat 重新打开；已完成的回答保存在原会话中。")
        if not body.question.strip():
            raise HTTPException(422, "问题不能为空。")
        return ready().ask(body.question, str(body.session_id) if body.session_id else None, body.mode)

    @app.post("/api/chat/stream")
    def chat_stream(body: ChatRequest):
        if not body.question.strip():
            raise HTTPException(422, "问题不能为空。")
        return StreamingResponse(chat_events(ready(), body.question,
            str(body.session_id) if body.session_id else None, body.mode),
            media_type="application/x-ndjson", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/sessions/{session_id}")
    def session(session_id: UUID):
        return {"turns": ready().store.turns(str(session_id))}

    return app
