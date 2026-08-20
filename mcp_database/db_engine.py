"""数据库引擎层。

职责:
1. 解析 JDBC URL（jdbc:mysql:// 等）并转换为 SQLAlchemy URL；
2. 支持内置驱动（MySQL/PostgreSQL/SQL Server/Oracle/SQLite）；
3. 支持自定义 JDBC 驱动（driver_class + jar_path，经 jaydebeapi 加载）；
4. 执行查询与写语句，强制只读策略。

只读策略（两层）:
- 全局只读（Settings.readonly=True）: 所有连接禁止写操作；
- 连接级只读（记录 readonly=True）: 该连接禁止写操作。
"""
from __future__ import annotations

import os
import re
import shutil
from typing import Any, Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import URL

from .config import Settings

# ---------------------------------------------------------------------------
# JDBC URL 解析
# ---------------------------------------------------------------------------

_JDBC_RE = re.compile(r"^jdbc:([a-zA-Z0-9]+):(.*)$", re.S)


class JdbcParseError(ValueError):
    """JDBC URL 无法识别时抛出。"""


def parse_jdbc_url(jdbc_url: str) -> dict[str, Any]:
    """解析 JDBC URL，返回结构化信息。

    支持:
      jdbc:mysql://host:port/db?params
      jdbc:postgresql://host:port/db
      jdbc:sqlserver://host:port;databaseName=db;...
      jdbc:oracle:thin:@host:port/service
      jdbc:sqlite:path
    非 jdbc: 开头视为 SQLAlchemy URL，原样透传。
    """
    m = _JDBC_RE.match(jdbc_url.strip())
    if not m:
        return {"type": "sqlalchemy", "url": jdbc_url.strip()}
    vendor = m.group(1).lower()
    rest = m.group(2)
    if vendor in ("mysql", "mariadb"):
        return _parse_generic(rest, driver="mysql+pymysql")
    if vendor == "postgresql":
        return _parse_generic(rest, driver="postgresql+psycopg2")
    if vendor == "sqlserver":
        return _parse_sqlserver(rest)
    if vendor == "oracle":
        return _parse_oracle(rest)
    if vendor == "sqlite":
        return {"type": "sqlite", "path": rest}
    raise JdbcParseError(f"不支持的 JDBC 协议: {vendor}")


def _split_userinfo(rest: str) -> tuple[Optional[str], Optional[str], str]:
    """从 host 段拆出 user:pass@ 前缀，返回 (username, password, hostpart)。"""
    userinfo, hostpart = None, rest
    if "@" in rest:
        userinfo, hostpart = rest.rsplit("@", 1)
    username, password = None, None
    if userinfo:
        if ":" in userinfo:
            username, password = userinfo.split(":", 1)
        else:
            username = userinfo
    return username, password, hostpart


def _parse_generic(rest: str, driver: str) -> dict[str, Any]:
    """解析 jdbc:mysql://user:pass@host:port/db?k=v 形式。"""
    rest = rest.strip()
    if rest.startswith("//"):
        rest = rest[2:]
    query: dict[str, str] = {}
    if "?" in rest:
        rest, qs = rest.split("?", 1)
        for pair in qs.split("&"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                query[k] = v
    username, password, hostpart = _split_userinfo(rest)
    database = None
    if "/" in hostpart:
        hostpart, database = hostpart.split("/", 1)
        database = database.split("?", 1)[0]
    host, port = hostpart, None
    if ":" in hostpart:
        host, port = hostpart.split(":", 1)
        port = int(port) if port else None
    return {
        "type": "generic",
        "driver": driver,
        "host": host or "localhost",
        "port": port,
        "database": database,
        "username": username,
        "password": password,
        "query": query,
    }


def _parse_sqlserver(rest: str) -> dict[str, Any]:
    """解析 jdbc:sqlserver://host:port;databaseName=db;encrypt=true 形式。"""
    rest = rest.strip()
    if rest.startswith("//"):
        rest = rest[2:]
    parts = [p for p in rest.split(";") if p]
    hostpart = parts[0] if parts else ""
    host, port = hostpart, 1433
    if ":" in hostpart:
        host, port = hostpart.rsplit(":", 1)
        port = int(port) if port.isdigit() else 1433
    props: dict[str, str] = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            props[k.strip()] = v.strip()
    return {
        "type": "mssql",
        "host": host or "localhost",
        "port": port,
        "database": props.pop("databaseName", None) or props.pop("database", None),
        "query": {"driver": "ODBC Driver 17 for SQL Server", **props},
    }


def _parse_oracle(rest: str) -> dict[str, Any]:
    """解析 jdbc:oracle:thin:@host:port/service 形式。"""
    rest = rest.strip()
    if rest.startswith("@"):
        rest = rest[1:]
    host, port, database = "localhost", 1521, None
    parts = rest.split("/", 1)
    hostport = parts[0]
    if len(parts) == 2:
        database = parts[1]
    if ":" in hostport:
        host, port = hostport.rsplit(":", 1)
        port = int(port) if port.isdigit() else 1521
    return {"type": "oracle", "host": host, "port": port, "database": database, "query": {}}


# ---------------------------------------------------------------------------
# 连接构建
# ---------------------------------------------------------------------------

_BUILTIN_TYPES = {"auto", "mysql", "postgresql", "sqlserver", "oracle", "sqlite"}


def is_custom_driver(record: dict[str, Any]) -> bool:
    return (record.get("driver_type") or "auto").strip().lower() == "custom"


def build_engine(record: dict[str, Any]) -> Engine:
    """根据连接记录构建 SQLAlchemy Engine（内置驱动）。"""
    driver_type = (record.get("driver_type") or "auto").strip().lower()
    jdbc_url = (record.get("jdbc_url") or "").strip()
    username = record.get("username") or None
    password = record.get("password") or None

    if driver_type == "auto":
        driver_type = _auto_detect(jdbc_url)

    if not jdbc_url.startswith("jdbc:"):
        return create_engine(jdbc_url, pool_pre_ping=True)

    parsed = parse_jdbc_url(jdbc_url)
    ptype = parsed.get("type")
    username = username or parsed.get("username")
    password = password or parsed.get("password")

    if ptype == "generic":
        url = URL.create(
            parsed["driver"], username=username, password=password,
            host=parsed.get("host"), port=parsed.get("port"),
            database=parsed.get("database"), query=parsed.get("query") or {},
        )
    elif ptype == "mssql":
        url = URL.create(
            "mssql+pyodbc", username=username, password=password,
            host=parsed.get("host"), port=parsed.get("port"),
            database=parsed.get("database"), query=parsed.get("query") or {},
        )
    elif ptype == "oracle":
        url = URL.create(
            "oracle+oracledb", username=username, password=password,
            host=parsed.get("host"), port=parsed.get("port"),
            database=parsed.get("database"), query=parsed.get("query") or {},
        )
    elif ptype == "sqlite":
        path = parsed.get("path", "")
        if path.startswith("/") and not path.startswith("//"):
            path = path[1:]
        url = URL.create("sqlite", database=path)
    else:
        raise JdbcParseError(f"无法解析 JDBC URL: {jdbc_url}")

    return create_engine(url, pool_pre_ping=True)


def _auto_detect(jdbc_url: str) -> str:
    m = _JDBC_RE.match(jdbc_url.strip())
    if not m:
        return "sqlalchemy"
    return {"mysql": "mysql", "mariadb": "mysql", "postgresql": "postgresql",
            "sqlserver": "sqlserver", "oracle": "oracle", "sqlite": "sqlite"}.get(m.group(1).lower(), "custom")


def _jvm_is_x64(dll_path: str) -> bool:
    """读取 PE 头判断 jvm.dll 是否为 64 位。"""
    try:
        with open(dll_path, "rb") as f:
            f.seek(0x3C)
            pe_off = int.from_bytes(f.read(4), "little")
            f.seek(pe_off + 4)
            machine = int.from_bytes(f.read(2), "little")
            return machine == 0x8664
    except OSError:
        return False


def _find_jvm_dll() -> Optional[str]:
    """探测可用的 64 位 JVM jvm.dll，返回路径；未找到返回 None。

    探测顺序: config.json 的 server.jvm_path -> JAVA_HOME -> PATH 中的
    java.exe -> 常见 JDK 安装目录。
    """
    candidates: list[str] = []

    def add(java_home: str) -> None:
        if not java_home:
            return
        base = os.path.normpath(java_home)
        candidates.append(os.path.join(base, "jre", "bin", "server", "jvm.dll"))
        candidates.append(os.path.join(base, "bin", "server", "jvm.dll"))

    cfg_jvm = Settings.load().jvm_path
    if cfg_jvm:
        if cfg_jvm.lower().endswith("jvm.dll"):
            candidates.append(cfg_jvm)
        else:
            add(cfg_jvm)
    add(os.environ.get("JAVA_HOME", ""))
    java_exe = shutil.which("java")
    if java_exe:
        add(os.path.dirname(os.path.dirname(java_exe)))
    for root in (
        r"C:\Program Files\Java",
        r"C:\Program Files\Eclipse Adoptium",
        r"C:\Program Files\Microsoft",
        r"C:\Program Files\Zulu",
        r"C:\Program Files (x86)\Java",
        r"D:\Program Files\Java",
        r"D:\Program Files\Eclipse Adoptium",
        r"D:\Program Files\Microsoft",
    ):
        if os.path.isdir(root):
            for name in os.listdir(root):
                add(os.path.join(root, name))
    for p in candidates:
        if os.path.isfile(p) and _jvm_is_x64(p):
            return p
    return None


def _ensure_jvm() -> None:
    """确保自定义 JDBC 驱动可用的 64 位 JVM 已就绪。"""
    try:
        import jpype
    except ImportError as e:
        raise RuntimeError(
            "未安装 JPype1，无法使用自定义 JDBC 驱动。"
            "请执行: .venv\\Scripts\\pip install JPype1 jaydebeapi"
        ) from e
    if jpype.isJVMStarted():
        return
    jvm_dll = _find_jvm_dll()
    if not jvm_dll:
        raise RuntimeError(
            "未找到可用的 64 位 JVM（jvm.dll）。\n"
            "请在 config.json 的 server.jvm_path 中配置 JDK 路径"
            "（JDK 根目录或 jvm.dll 完整路径），例如: "
            r"D:\Program Files\Java\jdk-17\bin\server\jvm.dll"
        )
    try:
        jpype.startJVM(jvm_dll)
    except Exception as e:
        raise RuntimeError(
            f"JVM 启动失败: {e}\n"
            "请检查 config.json 的 server.jvm_path 配置的 JDK 路径是否正确"
            "（需 64 位 JDK 8+，JPype1 需固定 1.4.x 以兼容 JDK 8），例如: "
            r"D:\Program Files\Java\jdk-8\bin\server\jvm.dll"
        ) from e


class _JdbcCursor:
    """jaydebeapi 风格 cursor 的最小实现，基于 JPype 直接操作 JDBC。

    背景：JPype 1.4.1 + JDK 8 下 DriverManager.registerDriver 不生效
    （getConnection 始终报 No suitable driver），因此改为驱动实例直连，
    这里补齐 cursor 接口供上层 SQL 执行使用。
    """

    def __init__(self, jconn: Any, jpype: Any):
        self._jpype = jpype
        self._jconn = jconn
        self._stmt = None
        self._rs = None
        self.description = None
        self.rowcount = -1

    def execute(self, sql: str, params: Optional[list] = None):
        if params:
            self._stmt = self._jconn.prepareStatement(sql)
            for i, v in enumerate(params, start=1):
                if v is None:
                    self._stmt.setNull(i, self._jpype.JClass("java.sql.Types").NULL)
                else:
                    self._stmt.setObject(i, v)
            self._stmt.execute()
        else:
            self._stmt = self._jconn.createStatement()
            self._stmt.execute(sql)
        self._rs = self._stmt.getResultSet()
        if self._rs is not None:
            md = self._rs.getMetaData()
            n = int(md.getColumnCount())
            self.description = [(str(md.getColumnLabel(i)),) for i in range(1, n + 1)]
        self.rowcount = int(self._stmt.getUpdateCount())

    def fetchmany(self, size: int):
        if self._rs is None:
            return []
        rows: list[list[Any]] = []
        for _ in range(size):
            if not self._rs.next():
                break
            rows.append([self._rs.getObject(i + 1) for i in range(len(self.description))])
        return rows

    def close(self):
        for obj in (self._rs, self._stmt):
            if obj is not None:
                try:
                    obj.close()
                except Exception:
                    pass
        self._rs = None
        self._stmt = None


class _JdbcConnection:
    """jaydebeapi 风格连接对象的最小实现。"""

    def __init__(self, jconn: Any, jpype: Any):
        self._jconn = jconn
        self._jpype = jpype

    def cursor(self) -> _JdbcCursor:
        return _JdbcCursor(self._jconn, self._jpype)

    def close(self):
        try:
            self._jconn.close()
        except Exception:
            pass


def _jayde_connect(record: dict[str, Any]):
    """通过 JDBC 驱动实例建立自定义连接（兼容 JDK 8 / JPype 1.4.x）。"""
    _ensure_jvm()
    import jpype

    driver_class = (record.get("driver_class") or "").strip()
    if not driver_class:
        raise ValueError("自定义驱动必须提供 driver_class")
    url = (record.get("jdbc_url") or "").strip()
    jars = [p.strip() for p in (record.get("jar_path") or "").split(";") if p.strip()]
    username = (record.get("username") or "").strip()
    password = record.get("password") or ""
    if jars:
        # JVM 已由 _ensure_jvm 启动，jaydebeapi 的 jars 参数仅在 JVM 未启动时
        # 生效（通过 -Djava.class.path 传入），已启动时需手动加入 classpath。
        for j in jars:
            if not os.path.isfile(j):
                raise FileNotFoundError(f"驱动 jar 不存在: {j}")
            jpype.addClassPath(j)
    driver_cls = jpype.JClass(driver_class)
    props = jpype.JClass("java.util.Properties")()
    if username:
        props.setProperty("user", username)
    if password:
        props.setProperty("password", password)
    try:
        jconn = driver_cls().connect(url, props)
    except Exception as e:
        raise RuntimeError(f"JDBC 连接失败: {e}") from e
    if jconn is None:
        raise RuntimeError(f"JDBC 连接失败: 驱动未接受 URL {url}")
    return _JdbcConnection(jconn, jpype)


# ---------------------------------------------------------------------------
# SQL 执行
# ---------------------------------------------------------------------------

def is_query_sql(sql: str) -> bool:
    """粗略判断 SQL 是否为查询类语句（用于调试端点防护）。"""
    s = sql.strip().lstrip("(").lstrip()
    head = s.split(";", 1)[0].strip().split("\n")[0].strip().upper()
    return head.startswith(("SELECT", "WITH", "SHOW", "DESC", "DESCRIBE", "EXPLAIN", "PRAGMA"))


def _assert_writable(record: dict[str, Any], settings: Settings) -> None:
    if settings.readonly:
        raise PermissionError("服务处于全局只读模式，禁止写操作")
    if record.get("readonly"):
        raise PermissionError(f"连接 [{record.get('name')}] 是只读连接，禁止写操作")


def _run_via_sqlalchemy(record: dict[str, Any], settings: Settings, sql: str, params: Optional[dict], limit: int):
    engine = build_engine(record)
    try:
        with engine.connect() as conn:
            result = conn.execute(text(sql), params or {})
            if result.returns_rows:
                columns = [str(k) for k in result.keys()]
                rows, truncated = [], False
                for i, row in enumerate(result):
                    if i >= limit:
                        truncated = True
                        break
                    rows.append([_json_safe(v) for v in row])
                return {"columns": columns, "rows": rows, "rowcount": result.rowcount, "truncated": truncated}
            return {"columns": [], "rows": [], "rowcount": result.rowcount, "truncated": False}
    finally:
        engine.dispose()


def _run_via_jayde(record: dict[str, Any], settings: Settings, sql: str, params: Optional[list], limit: int):
    conn = _jayde_connect(record)
    try:
        cursor = conn.cursor()
        try:
            cursor.execute(sql, params or [])
        except TypeError:
            cursor.execute(sql)
        columns: list[str] = []
        rows: list[list[Any]] = []
        truncated = False
        if cursor.description:
            columns = [str(d[0]) for d in cursor.description]
            for i, row in enumerate(cursor.fetchmany(limit + 1)):
                if i >= limit:
                    truncated = True
                    break
                rows.append([_json_safe(v) for v in row])
        rowcount = getattr(cursor, "rowcount", None)
        cursor.close()
        return {"columns": columns, "rows": rows, "rowcount": rowcount, "truncated": truncated}
    finally:
        try:
            conn.close()
        except Exception:
            pass


def run_query(record: dict[str, Any], settings: Settings, sql: str, params: Optional[list] = None,
              max_rows: Optional[int] = None) -> dict[str, Any]:
    """执行查询类语句，返回 {columns, rows, rowcount, truncated}。"""
    limit = max_rows or settings.max_rows
    if is_custom_driver(record):
        return _run_via_jayde(record, settings, sql, params, limit)
    return _run_via_sqlalchemy(record, settings, sql, params, limit)


def run_statement(record: dict[str, Any], settings: Settings, sql: str, params: Optional[list] = None) -> dict[str, Any]:
    """执行写语句（INSERT/UPDATE/DELETE/DDL），受只读策略约束。"""
    _assert_writable(record, settings)
    if is_custom_driver(record):
        conn = _jayde_connect(record)
        try:
            cursor = conn.cursor()
            try:
                cursor.execute(sql, params or [])
            except TypeError:
                cursor.execute(sql)
            rowcount = getattr(cursor, "rowcount", None)
            conn.commit()
            cursor.close()
            return {"rowcount": rowcount}
        finally:
            try:
                conn.close()
            except Exception:
                pass
    engine = build_engine(record)
    try:
        with engine.begin() as conn:
            result = conn.execute(text(sql), params or {})
            return {"rowcount": result.rowcount}
    finally:
        engine.dispose()


def test_connection(record: dict[str, Any], settings: Settings) -> dict[str, Any]:
    """测试连接可用性。"""
    try:
        if is_custom_driver(record):
            conn = _jayde_connect(record)
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT 1")
                cursor.close()
            finally:
                conn.close()
        else:
            engine = build_engine(record)
            try:
                with engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
            finally:
                engine.dispose()
        return {"ok": True, "message": "连接成功"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"连接失败: {exc}"}


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    try:
        return str(value)
    except Exception:  # noqa: BLE001
        return "<unserializable>"
