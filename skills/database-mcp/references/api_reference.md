---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: fd4c3ef4ce4b6c9610a835b5e43831c3_910c97039ba911f19bec525400826444
    ReservedCode1: skI1yURGFUPzCY6YoiW8kAgxfM1Ir/R3Zdx0BU1/xeg/2in9bggCyrwtTxfeBqShXcCLfKkbTh4/F9+9xQna2RR4lrxHLsN7wSnK5QNr/nzqVKpZxYOyQV7tOM66ZGmT4ZJijlSqoZVtjOC7nkbpCHlE6edLV90ywpUF+0RmBFhEzu1+IqQYH7evKpY=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: fd4c3ef4ce4b6c9610a835b5e43831c3_910c97039ba911f19bec525400826444
    ReservedCode2: skI1yURGFUPzCY6YoiW8kAgxfM1Ir/R3Zdx0BU1/xeg/2in9bggCyrwtTxfeBqShXcCLfKkbTh4/F9+9xQna2RR4lrxHLsN7wSnK5QNr/nzqVKpZxYOyQV7tOM66ZGmT4ZJijlSqoZVtjOC7nkbpCHlE6edLV90ywpUF+0RmBFhEzu1+IqQYH7evKpY=
---

# commanddb API 参考

MCP 服务名：`commanddb`（stdio 协议），项目位于 `D:\code\mcp\database`。

## 工具总览

| 工具 | 用途 | 是否需要用户确认 |
| --- | --- | --- |
| `list_connections` | 列出所有连接记录（密码掩码） | 否 |
| `add_connection` | 新增连接（AI 插入默认只读） | 配置变更，简要说明 |
| `update_connection` | 更新连接字段 | 配置变更，简要说明 |
| `remove_connection` | 删除连接记录 | 配置变更，简要说明 |
| `test_connection` | 测试连接（SELECT 1） | 否 |
| `run_query` | 执行查询类 SQL | 否 |
| `run_statement` | 执行写 SQL（受只读约束） | **必须展示 SQL 并获确认** |

## 工具参数与返回

### list_connections

- 入参：无
- 返回：连接记录列表，字段含 `id` / `name` / `driver_type` / `jdbc_url` / `readonly` / `remark` 等（密码掩码）

### add_connection

- 入参：
  - `name` (str, 必填)：连接名称
  - `jdbc_url` (str, 必填)：JDBC URL 或 SQLAlchemy URL
  - `driver_type` (str, 默认 `auto`)：`auto` / `mysql` / `postgresql` / `sqlserver` / `oracle` / `sqlite` / `custom`
  - `username` / `password` (str, 默认 "")
  - `readonly` (bool, 默认 `True`)：只读连接；AI 插入默认只读，可写须显式 `False`
  - `driver_class` (str)：自定义驱动类全名（`driver_type=custom` 时必填）
  - `jar_path` (str)：自定义驱动 jar 路径，多个用 `;` 分隔
  - `remark` (str)
- 返回：新增后的连接记录（密码掩码）

### update_connection

- 入参：`connection_id` (str, 必填) + 其余同 add_connection 的可选字段，`None` 表示不修改
- 返回：更新后的连接记录（密码掩码）

### remove_connection

- 入参：`connection_id` (str)
- 返回：删除结果提示

### test_connection

- 入参：`connection_id` (str)
- 返回：`{ok: bool, message: str}`

### run_query

- 入参：
  - `connection_id` (str, 必填)
  - `sql` (str, 必填)：查询语句（SELECT/WITH/SHOW/DESC/EXPLAIN 等），建议用 `?` 占位符
  - `params` (list, 可选)
  - `max_rows` (int, 可选)：默认服务配置 500
- 返回：`{columns: [列名], rows: [[值]], rowcount, truncated: bool}`；`truncated=true` 表示结果被截断

### run_statement

- 入参：
  - `connection_id` (str, 必填)
  - `sql` (str, 必填)：写语句（INSERT/UPDATE/DELETE/DDL）
  - `params` (list, 可选)
- 返回：`{rowcount: 影响行数}`
- 限制：全局只读模式或连接只读时拒绝执行

## 只读策略

- 双层强制：全局只读（config `readonly` 或启动参数 `--readonly`）+ 连接级 `readonly`。
- 任意一层只读，`run_statement` 均拒绝；不得尝试绕过。

## 自定义 JDBC 驱动注意

- 连接 `driver_type=custom` 走 jaydebeapi/JPype 直连：`jpype.addClassPath(jar)` + 驱动类实例 `.connect(url, props)`。
- JDK 8 兼容需固定 JPype1 1.4.x；`config.json` 的 `server.jvm_path` 可指定 JDK 路径。
- 达梦示例：驱动类 `dm.jdbc.driver.DmDriver`，jar 位于 `D:\tools\repo\com\dameng\Dm8JdbcDriver18\8.1.1.193\Dm8JdbcDriver18-8.1.1.193.jar`。
*（内容由AI生成，仅供参考）*
