"""Web 管理界面（FastAPI）。

功能:
- GET  /                      连接维护单页
- GET  /api/config            全局配置（只读模式等）
- GET  /api/connections       连接列表
- POST /api/connections       新增连接
- PUT  /api/connections/{id}  更新连接
- DELETE /api/connections/{id} 删除连接
- POST /api/connections/{id}/test 测试连接
- POST /api/connections/{id}/query 在连接上执行查询（供页面调试）
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .config import Settings
from .connection_store import ConnectionStore
from .db_engine import is_query_sql, run_query as _run_query
from .db_engine import run_statement as _run_statement
from .db_engine import test_connection as _test_connection

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class ConnectionIn(BaseModel):
    name: str
    jdbc_url: str
    driver_type: str = "auto"
    username: str = ""
    password: str = ""
    readonly: bool = True
    driver_class: str = ""
    jar_path: str = ""
    remark: str = ""


class ConnectionPatch(BaseModel):
    name: Optional[str] = None
    jdbc_url: Optional[str] = None
    driver_type: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None
    readonly: Optional[bool] = None
    driver_class: Optional[str] = None
    jar_path: Optional[str] = None
    remark: Optional[str] = None


class QueryIn(BaseModel):
    sql: str
    params: Optional[list] = None
    max_rows: Optional[int] = None


def create_web_app(store: ConnectionStore, settings: Settings) -> FastAPI:
    app = FastAPI(title="CommandDB - 连接管理", version="1.0.0")
    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
    )

    @app.get("/")
    def index():
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/api/config")
    def get_config():
        return {"readonly": settings.readonly, "max_rows": settings.max_rows, "statement_timeout": settings.statement_timeout}

    @app.get("/api/connections")
    def list_connections():
        store.reload()
        return store.list(include_password=False)

    @app.post("/api/connections")
    def create_connection(body: ConnectionIn):
        try:
            return store.add(**body.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.put("/api/connections/{connection_id}")
    def update_connection(connection_id: str, body: ConnectionPatch):
        rec = store.update(connection_id, body.model_dump(exclude_none=True))
        if rec is None:
            raise HTTPException(status_code=404, detail="连接记录不存在")
        return rec

    @app.delete("/api/connections/{connection_id}")
    def delete_connection(connection_id: str):
        ok = store.remove(connection_id)
        if not ok:
            raise HTTPException(status_code=404, detail="连接记录不存在")
        return {"ok": True}

    @app.post("/api/connections/{connection_id}/test")
    def test_connection(connection_id: str):
        rec = store.get(connection_id, include_password=True)
        if rec is None:
            raise HTTPException(status_code=404, detail="连接记录不存在")
        return _test_connection(rec, settings)

    @app.post("/api/connections/{connection_id}/query")
    def query(connection_id: str, body: QueryIn):
        rec = store.get(connection_id, include_password=True)
        if rec is None:
            raise HTTPException(status_code=404, detail="连接记录不存在")
        if not is_query_sql(body.sql):
            # 非查询类语句需满足可写约束（全局只读 + 连接只读）
            if settings.readonly:
                raise HTTPException(status_code=403, detail="服务处于全局只读模式，禁止写操作")
            if rec.get("readonly"):
                raise HTTPException(status_code=403, detail="连接为只读连接，禁止写操作")
            try:
                return _run_statement(rec, settings, body.sql, params=body.params)
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(status_code=400, detail=str(exc))
        try:
            return _run_query(rec, settings, body.sql, params=body.params, max_rows=body.max_rows)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=str(exc))

    return app
