"""MCP Server 定义（FastMCP）。

对外暴露的 Tools:
    list_connections   - 列出所有已托管的数据库连接
    add_connection     - 新增数据库连接（AI 插入默认只读）
    update_connection  - 更新连接记录
    remove_connection  - 删除连接记录
    test_connection    - 测试指定连接是否可用
    run_query          - 在指定连接上执行查询类 SQL（SELECT 等）
    run_statement      - 在指定连接上执行写 SQL（受只读策略约束）

说明:
- add_connection 默认 readonly=True，确保 AI 插入的连接不可写；
  如需 AI 创建可写连接，显式传 readonly=False（全局只读模式会拒绝）。
- run_statement 受全局只读 + 连接级只读双重约束。
"""
from __future__ import annotations

from typing import Any, Optional

from mcp.server.fastmcp import FastMCP

from .config import Settings
from .connection_store import ConnectionStore
from .db_engine import run_query as _run_query
from .db_engine import run_statement as _run_statement
from .db_engine import test_connection as _test_connection

SERVER_NAME = "commanddb"
SERVER_VERSION = "1.0.0"


def create_mcp_server(store: ConnectionStore, settings: Settings) -> FastMCP:
    """创建并配置 MCP Server 实例。"""

    mcp = FastMCP(
        SERVER_NAME,
        instructions=(
            "托管数据库连接的 MCP 服务。可查询连接列表、新增/删除连接、"
            "测试连接，并在指定连接上执行 SQL。服务可能处于全局只读模式，"
            "只读连接禁止写操作。"
        ),
    )

    # ------------------------------------------------------------------
    # 连接管理
    # ------------------------------------------------------------------
    @mcp.tool()
    def list_connections() -> list[dict[str, Any]]:
        """列出所有已托管的数据库连接记录（密码以掩码显示）。

        Returns:
            连接记录列表，字段含 id/name/driver_type/jdbc_url/readonly/remark 等。
        """
        store.reload()
        return store.list(include_password=False)

    @mcp.tool()
    def add_connection(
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
        """新增一条数据库连接记录。

        支持 JDBC URL（如 jdbc:mysql://host:3306/db?useSSL=false）或 SQLAlchemy URL。
        driver_type 可选: auto / mysql / postgresql / sqlserver / oracle / sqlite / custom。
        使用自定义 JDBC 驱动时 driver_type=custom，并填写 driver_class（驱动类全名）
        与 jar_path（jar 文件路径，多个用 ; 分隔）。

        Args:
            name: 连接名称，如 "订单库-主"。
            jdbc_url: JDBC URL 或 SQLAlchemy URL。
            driver_type: 驱动类型，默认 auto 自动识别。
            username: 用户名。
            password: 密码。
            readonly: 是否只读连接，默认 True（AI 插入的连接默认只读）。
            driver_class: 自定义驱动类全名（driver_type=custom 时必填）。
            jar_path: 自定义驱动 jar 文件路径，多个用 ; 分隔。
            remark: 备注。

        Returns:
            新增后的连接记录（密码掩码）。
        """
        rec = store.add(
            name=name, jdbc_url=jdbc_url, driver_type=driver_type,
            username=username, password=password, readonly=readonly,
            driver_class=driver_class, jar_path=jar_path, remark=remark,
        )
        return rec

    @mcp.tool()
    def update_connection(
        connection_id: str,
        name: Optional[str] = None,
        jdbc_url: Optional[str] = None,
        driver_type: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        readonly: Optional[bool] = None,
        driver_class: Optional[str] = None,
        jar_path: Optional[str] = None,
        remark: Optional[str] = None,
    ) -> dict[str, Any]:
        """更新已有数据库连接记录（只更新传入的字段）。

        Args:
            connection_id: 连接记录 ID（来自 list_connections）。
            其余字段同 add_connection，None 表示不修改。

        Returns:
            更新后的连接记录（密码掩码）。
        """
        patch = {
            "name": name, "jdbc_url": jdbc_url, "driver_type": driver_type,
            "username": username, "password": password, "readonly": readonly,
            "driver_class": driver_class, "jar_path": jar_path, "remark": remark,
        }
        rec = store.update(connection_id, patch)
        if rec is None:
            raise ValueError(f"连接记录不存在: {connection_id}")
        return rec

    @mcp.tool()
    def remove_connection(connection_id: str) -> str:
        """删除一条数据库连接记录。

        Args:
            connection_id: 连接记录 ID。

        Returns:
            删除结果提示。
        """
        ok = store.remove(connection_id)
        if not ok:
            raise ValueError(f"连接记录不存在: {connection_id}")
        return f"已删除连接记录 {connection_id}"

    @mcp.tool()
    def test_connection(connection_id: str) -> dict[str, Any]:
        """测试指定数据库连接是否可用（执行 SELECT 1）。

        Args:
            connection_id: 连接记录 ID。

        Returns:
            {ok: bool, message: str}
        """
        rec = store.get(connection_id, include_password=True)
        if rec is None:
            raise ValueError(f"连接记录不存在: {connection_id}")
        return _test_connection(rec, settings)

    # ------------------------------------------------------------------
    # SQL 执行（AI 接管操作数据库连接）
    # ------------------------------------------------------------------
    @mcp.tool()
    def run_query(
        connection_id: str,
        sql: str,
        params: Optional[list] = None,
        max_rows: Optional[int] = None,
    ) -> dict[str, Any]:
        """在指定连接上执行查询类 SQL（SELECT/WITH/SHOW/DESC 等）。

        Args:
            connection_id: 连接记录 ID。
            sql: 查询语句，建议使用占位符 ? 并配合 params 传参。
            params: 查询参数列表（可选）。
            max_rows: 返回行数上限，默认取服务配置（500）。

        Returns:
            {columns: [列名], rows: [[值]], rowcount, truncated: 是否截断}
        """
        rec = store.get(connection_id, include_password=True)
        if rec is None:
            raise ValueError(f"连接记录不存在: {connection_id}")
        return _run_query(rec, settings, sql, params=params, max_rows=max_rows)

    @mcp.tool()
    def run_statement(
        connection_id: str,
        sql: str,
        params: Optional[list] = None,
    ) -> dict[str, Any]:
        """在指定连接上执行写 SQL（INSERT/UPDATE/DELETE/DDL）。

        只读限制: 服务处于全局只读模式或连接被标记为只读时，将拒绝执行。

        Args:
            connection_id: 连接记录 ID。
            sql: 写语句。
            params: 参数列表（可选）。

        Returns:
            {rowcount: 影响行数}
        """
        rec = store.get(connection_id, include_password=True)
        if rec is None:
            raise ValueError(f"连接记录不存在: {connection_id}")
        return _run_statement(rec, settings, sql, params=params)

    return mcp
