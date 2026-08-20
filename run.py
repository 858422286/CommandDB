"""CommandDB 服务启动入口。

用法:
    python run.py                     # 启动 Web 管理页（+ 可选 SSE 端口，见 config.json）
    python run.py --mcp-stdio         # 纯 stdio 模式（供 MCP 客户端配置使用）
    python run.py --sse-port 8900     # 同时以 SSE 模式暴露 MCP 服务
    python run.py --readonly          # 覆盖为全局只读模式
    python run.py --config my.json    # 使用自定义配置文件

MCP 客户端配置示例（claude_desktop_config.json 等）:
    {
      "mcpServers": {
        "commanddb": {
          "command": "D:\\\\code\\\\mcp\\\\database\\\\.venv\\\\Scripts\\\\python.exe",
          "args": ["D:\\\\code\\\\mcp\\\\database\\\\run.py", "--mcp-stdio"]
        }
      }
    }
"""
from __future__ import annotations

import argparse
import sys
import threading

from mcp_database.config import Settings
from mcp_database.connection_store import ConnectionStore
from mcp_database.mcp_server import create_mcp_server
from mcp_database.web_ui import create_web_app


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="CommandDB Service")
    parser.add_argument("--config", default=None, help="配置文件路径（默认 config.json）")
    parser.add_argument("--mcp-stdio", action="store_true", help="以 stdio 模式运行 MCP 服务")
    parser.add_argument("--sse-port", type=int, default=None, help="以 SSE 模式运行 MCP 服务（指定端口）")
    parser.add_argument("--web-port", type=int, default=None, help="Web 管理页端口")
    parser.add_argument("--readonly", action="store_true", help="强制全局只读模式")
    return parser.parse_args(argv)


def _log(msg: str) -> None:
    # stdio 模式下 stdout 是 MCP 协议通道，日志一律走 stderr；英文避免 GBK 控制台乱码
    print(f"[commanddb] {msg}", file=sys.stderr, flush=True)


def run_stdio(store: ConnectionStore, settings: Settings) -> None:
    mcp = create_mcp_server(store, settings)
    mcp.run(transport="stdio")


def run_sse(store: ConnectionStore, settings: Settings, port: int) -> None:
    mcp = create_mcp_server(store, settings)
    mcp.settings.port = port
    mcp.settings.host = settings.web_host
    _log(f"MCP SSE 服务监听 http://{settings.web_host}:{port}")
    mcp.run(transport="sse")


def run_web(store: ConnectionStore, settings: Settings) -> None:
    import uvicorn

    app = create_web_app(store, settings)
    _log(f"Web 管理页: http://{settings.web_host}:{settings.web_port}")
    uvicorn.run(app, host=settings.web_host, port=settings.web_port, log_level="warning")


def main(argv=None) -> int:
    args = parse_args(argv)
    settings = Settings.load(args.config)
    if args.readonly:
        settings.readonly = True
    if args.web_port:
        settings.web_port = args.web_port
    if args.sse_port:
        settings.sse_port = args.sse_port

    store = ConnectionStore(settings)
    _log(f"数据文件: {settings.data_path}")
    _log(f"全局只读模式: {'开启' if settings.readonly else '关闭'}")

    if args.mcp_stdio:
        # 纯 stdio：不启动任何其他服务，防止 stdout 污染协议
        run_stdio(store, settings)
        return 0

    threads = []
    threads.append(threading.Thread(target=run_web, args=(store, settings), daemon=True))
    if settings.sse_port and settings.sse_port > 0:
        threads.append(threading.Thread(target=run_sse, args=(store, settings, settings.sse_port), daemon=True))

    for t in threads:
        t.start()
    try:
        for t in threads:
            t.join()
    except KeyboardInterrupt:
        _log("正在退出...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
