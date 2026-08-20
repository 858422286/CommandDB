---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: fd4c3ef4ce4b6c9610a835b5e43831c3_e2ef73e49bac11f18cca525400e6dd8f
    ReservedCode1: TqabSVkqbsQ+Mdh7poIZ9DY7IvbZJKqk2RkN9lA+jGYFp3e1Lw57dSs2/pYFJyfWMbUeoX7rUZ8DzD+zP0p3QWgxfdMG21eu6Mn5eQ9qqGK0ZcNboL867i+3n3t+RgfvJ9D8Gl6gxb4IpZZcJiqlbpAGJB6+20GZoUt6y8fCnErNsmqcwP423JDAmF4=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: fd4c3ef4ce4b6c9610a835b5e43831c3_e2ef73e49bac11f18cca525400e6dd8f
    ReservedCode2: TqabSVkqbsQ+Mdh7poIZ9DY7IvbZJKqk2RkN9lA+jGYFp3e1Lw57dSs2/pYFJyfWMbUeoX7rUZ8DzD+zP0p3QWgxfdMG21eu6Mn5eQ9qqGK0ZcNboL867i+3n3t+RgfvJ9D8Gl6gxb4IpZZcJiqlbpAGJB6+20GZoUt6y8fCnErNsmqcwP423JDAmF4=
---

# CommandDB · 数据库指挥中心

> **让 AI 直接指挥你的数据库。**
> CommandDB 是一个托管数据库连接的 MCP（Model Context Protocol）服务：AI 客户端通过标准 MCP 协议即可查询连接、执行 SQL，并配有 Web 维护页面。一句话接入，即插即用。

<p align="center">
  <b>🛰️ AI 指挥 · 🗄️ 数据库执行 · 🔒 只读双保险</b>
</p>

---

## 为什么用 CommandDB？

| 痛点 | CommandDB 的解法 |
| --- | --- |
| AI 每次都要你手动配数据库连接 | 集中托管连接，AI 可自助查询/新增/测试 |
| SQL 乱写、误删数据 | 双层只读策略：全局只读 + 连接级只读，AI 插入的连接默认只读 |
| 八种数据库、八套驱动、八种写法 | 统一 JDBC URL 入口，自动转换对应驱动 |
| 老系统只有 JDBC 驱动（达梦/Oracle 等） | `custom` 类型直接加载任意 jar，无需改造 |
| 想可视化维护连接 | 自带 Web 管理页，增删改查 + 调试查询 |

## ✨ 特性

- **即插即用**：Python 3.11 + FastMCP，虚拟环境隔离，一条命令启动
- **多库兼容**：MySQL / PostgreSQL / SQL Server / Oracle / SQLite，JDBC URL 自动识别
- **自定义驱动**：`driver_type=custom` + `driver_class` + `jar_path`，支持达梦等国产数据库
- **双层只读**：全局只读（config / `--readonly`）+ 连接级只读，写操作每次执行前重新校验
- **AI 安全默认值**：AI 新增的连接默认只读，杜绝“AI 顺手删库”
- **Web 维护页**：FastAPI + 单页应用，可视化连接管理
- **JVM 自动探测**：JAVA_HOME → PATH → 常见安装目录，兼容 JDK 8

## 🚀 快速开始

```bat
cd D:\code\mcp\CommandDB
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
start.bat
```

启动后打开 `http://127.0.0.1:8765` 维护连接记录。

## 🤖 接入 AI 客户端（MCP stdio）

在 `claude_desktop_config.json` 或任意 MCP 客户端配置中加入：

```json
{
  "mcpServers": {
    "commanddb": {
      "command": "D:\\code\\mcp\\CommandDB\\.venv\\Scripts\\python.exe",
      "args": ["D:\\code\\mcp\\CommandDB\\run.py", "--mcp-stdio"]
    }
  }
}
```

重启客户端，AI 即可通过以下能力操作数据库：

| Tool | 说明 |
| --- | --- |
| `list_connections` | 列出所有连接记录（密码掩码） |
| `add_connection` | 新增连接，默认 `readonly=True` |
| `update_connection` | 更新连接记录 |
| `remove_connection` | 删除连接记录 |
| `test_connection` | 测试连接（SELECT 1） |
| `run_query` | 在指定连接执行查询 SQL |
| `run_statement` | 在指定连接执行写 SQL（受只读约束） |

## 🏗️ 架构一览

```
┌─────────────┐   MCP stdio / SSE   ┌──────────────────┐
│  AI 客户端   │ ──────────────────► │   CommandDB      │
│ (Claude 等) │                     │   run.py         │
└─────────────┘                     │   ├─ MCP Tools   │
                                    │   └─ Web UI      │
┌─────────────┐      HTTP 8765      │        │         │
│  浏览器      │ ──────────────────► │        ▼         │
└─────────────┘                     │  ConnectionStore │
                                    └────────┬─────────┘
                                             ▼
                                    data/connections.json
                                             ▼
                          ┌───────────┬───────────┬───────────┐
                          │  MySQL    │ PostgreSQL│  达梦等    │
                          └───────────┴───────────┴───────────┘
```

## 🔒 只读策略

1. **全局只读**（`config.json` 或 `--readonly`）：所有连接禁止写操作；
2. **连接级只读**（`readonly=true`）：该连接禁止写操作；
3. `run_statement` 每次执行前重新校验以上两层，双保险。

## ⚙️ 配置说明

`config.json`：

```json
{
  "server": {
    "readonly": false,      // 全局只读模式
    "web_host": "127.0.0.1",
    "web_port": 8765,       // Web 管理页端口
    "sse_port": 0,          // MCP SSE 端口，0 表示不启用
    "data_file": "data/connections.json"
  },
  "query": {
    "max_rows": 500,        // 查询默认返回行数上限
    "statement_timeout": 30
  }
}
```

## 🔧 自定义 JDBC 驱动（国产库 / 老库）

`driver_type=custom` 经 jaydebeapi 加载 JDBC 驱动，依赖本机 64 位 JVM（Java 8+，JPype1 固定 1.4.x 以兼容 JDK 8）。
JVM 查找顺序：`config.json` 的 `server.jvm_path` → `JAVA_HOME` → PATH 中的 `java` → 常见 JDK 安装目录。

`server.jvm_path` 可填 JDK 根目录或 jvm.dll 完整路径，留空则自动探测：

```json
{
  "server": {
    "jvm_path": "D:\\Program Files\\Java\\jdk-17\\bin\\server\\jvm.dll"
  }
}
```

连接示例（Oracle 老库）：

```json
{
  "name": "老系统-Oracle",
  "driver_type": "custom",
  "jdbc_url": "jdbc:oracle:thin:@192.168.1.10:1521:ORCL",
  "driver_class": "oracle.jdbc.OracleDriver",
  "jar_path": "D:\\drivers\\ojdbc8.jar",
  "username": "scott",
  "password": "tiger",
  "readonly": true
}
```

## 📁 目录结构

```
├── run.py                  # 启动入口
├── start.bat               # 一键启动脚本
├── config.json             # 全局配置
├── requirements.txt        # 依赖清单
├── web\index.html          # 连接维护页面
├── data\connections.json   # 连接记录（运行时自动生成）
└── mcp_database\
    ├── config.py           # 配置加载
    ├── connection_store.py # 连接记录存储（含热同步 reload）
    ├── db_engine.py        # JDBC URL 解析 / 驱动适配 / SQL 执行
    ├── mcp_server.py       # MCP Tools
    └── web_ui.py           # Web REST API
```

## ⚠️ 安全提示

- 连接密码以明文保存在本地 `data/connections.json`，请勿在不可信环境使用；
- 生产/共享环境建议将 `readonly` 设为 `true`；
- Web 页面仅监听 `127.0.0.1`，如需局域网访问请自行加鉴权后再改 host。

## 📄 License

开源协议待定（欢迎 issue 建议）。

---

⭐ 如果 CommandDB 帮你省下了配数据库的时间，欢迎 Star 支持一下～
*（内容由AI生成，仅供参考）*
