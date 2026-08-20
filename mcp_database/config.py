"""全局配置加载与访问。

配置文件: 项目根目录 config.json
默认只读模式由 config.server.readonly 控制，可被命令行 --readonly 覆盖。
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = {
    "server": {
        "readonly": False,
        "web_host": "127.0.0.1",
        "web_port": 8765,
        "sse_port": 0,  # 0 表示不启用 SSE 模式的 MCP 服务
        "data_file": "data/connections.json",
        "jvm_path": "",  # 自定义 JDBC 驱动用：JDK 根目录或 jvm.dll 完整路径，留空则自动探测
    },
    "query": {
        "max_rows": 500,
        "statement_timeout": 30,
    },
}


@dataclass
class Settings:
    """运行时配置对象。"""

    readonly: bool = False
    web_host: str = "127.0.0.1"
    web_port: int = 8765
    sse_port: int = 0
    data_file: str = "data/connections.json"
    jvm_path: str = ""
    max_rows: int = 500
    statement_timeout: int = 30
    extra: dict = field(default_factory=dict)

    @property
    def data_path(self) -> Path:
        p = Path(self.data_file)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        return p

    @classmethod
    def load(cls, config_file: str | os.PathLike | None = None) -> "Settings":
        cfg_path = Path(config_file) if config_file else PROJECT_ROOT / "config.json"
        raw: dict = {}
        if cfg_path.exists():
            try:
                raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                raw = {}
        cfg = {**DEFAULT_CONFIG, **raw}
        server = {**DEFAULT_CONFIG["server"], **(cfg.get("server") or {})}
        query = {**DEFAULT_CONFIG["query"], **(cfg.get("query") or {})}
        return cls(
            readonly=bool(server.get("readonly", False)),
            web_host=str(server.get("web_host", "127.0.0.1")),
            web_port=int(server.get("web_port", 8765)),
            sse_port=int(server.get("sse_port", 0)),
            data_file=str(server.get("data_file", "data/connections.json")),
            jvm_path=str(server.get("jvm_path", "")).strip(),
            max_rows=int(query.get("max_rows", 500)),
            statement_timeout=int(query.get("statement_timeout", 30)),
            extra=raw,
        )
