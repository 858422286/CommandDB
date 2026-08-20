"""数据库连接记录存储（JSON 持久化，线程安全）。

记录字段:
    id          : 唯一标识（uuid4 十六进制）
    name        : 连接名称（业务名，如 "订单库-主"）
    driver_type : 驱动类型，内置为 mysql/postgresql/sqlserver/oracle/sqlite，
                  自定义 JDBC 驱动为 custom
    jdbc_url    : JDBC URL 或 SQLAlchemy URL
    driver_class: 自定义驱动类全名（driver_type=custom 时必填，如 com.mysql.cj.jdbc.Driver）
    jar_path    : 自定义驱动 jar 文件路径（可多个，用 ; 分隔）
    username    : 用户名
    password    : 密码
    readonly    : 连接级只读标记（True 时该连接禁止执行写操作）
    remark      : 备注
    created_at  : 创建时间 ISO 字符串
    updated_at  : 更新时间 ISO 字符串
"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .config import Settings

PASSWORD_MASK = "********"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ConnectionStore:
    """连接记录存储。"""

    def __init__(self, settings: Settings):
        self._path: Path = settings.data_path
        self._lock = threading.RLock()
        self._records: dict[str, dict[str, Any]] = {}
        self._last_mtime_ns: Optional[int] = None
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._load()

    # ---------- 持久化 ----------
    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            items = raw if isinstance(raw, list) else raw.get("connections", [])
            for item in items:
                if isinstance(item, dict) and item.get("id"):
                    self._records[str(item["id"])] = item
            self._last_mtime_ns = self._path.stat().st_mtime_ns
        except (json.JSONDecodeError, OSError):
            self._records = {}

    def _save(self) -> None:
        tmp = self._path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps({"connections": list(self._records.values())}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(self._path)
        try:
            self._last_mtime_ns = self._path.stat().st_mtime_ns
        except OSError:
            pass

    def reload(self) -> bool:
        """检测数据文件是否有变化（基于 mtime），有变化则重载内存快照。

        供 Web / MCP 等跨进程场景在读取前调用，实现文件变更后的热同步。

        Returns:
            True 表示文件已变化且重载成功；False 表示无变化、文件缺失或重载失败。
        """
        with self._lock:
            try:
                mtime = self._path.stat().st_mtime_ns
            except OSError:
                return False
            if mtime == self._last_mtime_ns:
                return False
            if not self._path.exists():
                return False
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                return False
            items = raw if isinstance(raw, list) else raw.get("connections", [])
            new_records: dict[str, dict[str, Any]] = {}
            for item in items:
                if isinstance(item, dict) and item.get("id"):
                    new_records[str(item["id"])] = item
            self._records = new_records
            self._last_mtime_ns = mtime
            return True

    # ---------- 查询 ----------
    def list(self, include_password: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            out = []
            for rec in self._records.values():
                out.append(self._public(rec, include_password=include_password))
            out.sort(key=lambda r: r["name"].lower())
            return out

    def get(self, connection_id: str, include_password: bool = False) -> Optional[dict[str, Any]]:
        with self._lock:
            rec = self._records.get(connection_id)
            return self._public(rec, include_password=include_password) if rec else None

    @staticmethod
    def _public(rec: dict[str, Any], include_password: bool) -> dict[str, Any]:
        item = dict(rec)
        item["password"] = rec.get("password", "") if include_password else PASSWORD_MASK
        return item

    # ---------- 写操作 ----------
    def add(
        self,
        *,
        name: str,
        jdbc_url: str,
        driver_type: str = "auto",
        username: str = "",
        password: str = "",
        readonly: bool = True,
        driver_class: str = "",
        jar_path: str = "",
        remark: str = "",
    ) -> dict[str, Any]:
        connection_id = uuid.uuid4().hex
        now = _now()
        rec = {
            "id": connection_id,
            "name": name.strip() or f"连接-{connection_id[:6]}",
            "driver_type": driver_type.strip() or "auto",
            "jdbc_url": jdbc_url.strip(),
            "driver_class": driver_class.strip(),
            "jar_path": jar_path.strip(),
            "username": username,
            "password": password,
            "readonly": bool(readonly),
            "remark": remark.strip(),
            "created_at": now,
            "updated_at": now,
        }
        if not rec["jdbc_url"]:
            raise ValueError("jdbc_url 不能为空")
        with self._lock:
            self._records[connection_id] = rec
            self._save()
        return self._public(rec, include_password=False)

    def update(self, connection_id: str, patch: dict[str, Any]) -> Optional[dict[str, Any]]:
        allowed = {
            "name", "driver_type", "jdbc_url", "driver_class", "jar_path",
            "username", "password", "readonly", "remark",
        }
        with self._lock:
            rec = self._records.get(connection_id)
            if not rec:
                return None
            for key, value in patch.items():
                if key in allowed and value is not None:
                    rec[key] = value
            rec["updated_at"] = _now()
            self._save()
            return self._public(rec, include_password=False)

    def remove(self, connection_id: str) -> bool:
        with self._lock:
            if connection_id not in self._records:
                return False
            del self._records[connection_id]
            self._save()
            return True
