---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: fd4c3ef4ce4b6c9610a835b5e43831c3_8f1522419ba911f19bec525400826444
    ReservedCode1: z+mA5vNIteDlrrVhtH4R0G935hvUpfe3zRETF/lFymxzy3JhRlvUBlZC7gu+wYdXABzY7YZ5C7zHo6jPCL0wWwgETI5L5DMNT38hKwzzaCXhcODaDYRimq0ax/nZmrUE7IlgWKY4e1jfU5XaT4ulbNaSbrS4aZoL7+JmaohBUfiBOH+UOuA2UIcoMnc=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: fd4c3ef4ce4b6c9610a835b5e43831c3_8f1522419ba911f19bec525400826444
    ReservedCode2: z+mA5vNIteDlrrVhtH4R0G935hvUpfe3zRETF/lFymxzy3JhRlvUBlZC7gu+wYdXABzY7YZ5C7zHo6jPCL0wWwgETI5L5DMNT38hKwzzaCXhcODaDYRimq0ax/nZmrUE7IlgWKY4e1jfU5XaT4ulbNaSbrS4aZoL7+JmaohBUfiBOH+UOuA2UIcoMnc=
---



# CommandDB

## Overview

本机托管了一个数据库 MCP 服务（`commanddb`），负责数据库连接管理并在指定连接上执行 SQL。本 skill 规定其使用规则，核心是**读写分流 + 写前确认**：

- 查询（SELECT/WITH/SHOW/DESC/EXPLAIN 等）→ 直接调用 `run_query`
- 写操作（INSERT/UPDATE/DELETE/DDL 等）→ **必须先展示 SQL，用户确认后才能执行**

## 工作流决策

```
用户提出数据库需求
  ├─ 查询/只读 → run_query 直接执行
  ├─ 写操作 → 1) 构造完整 SQL
  │          2) 向用户展示 SQL + 影响说明
  │          3) 用户明确确认（是/确认/执行）
  │          4) 才可调用 run_statement
  │          5) 未确认前严禁执行
  └─ 连接管理 → list_connections / add_connection / update_connection / remove_connection / test_connection
```

## 1. 查询数据（run_query）

用户需要读取、检索、统计数据库内容时，使用 `run_query`：

```
run_query(connection_id=<连接ID>, sql=<SELECT 语句>, params=<可选参数>, max_rows=<可选行数上限>)
```

规则：
- 参数化查询优先：SQL 中使用 `?` 占位符，值通过 `params` 传入，禁止直接拼接用户输入。
- 默认返回行数上限 500，结果含 `columns` / `rows` / `rowcount` / `truncated` 字段；`truncated=true` 表示结果被截断，需告知用户。
- 查询连接不确定时，先 `list_connections` 确认目标连接 ID。
- 查询类 SQL 不需要用户确认。

## 2. 写操作（run_statement）——必须用户确认

用户需要新增、修改、删除、建表等改变数据库状态的操作时，使用 `run_statement`：

```
run_statement(connection_id=<连接ID>, sql=<写语句>, params=<可选参数>)
```

**强制流程（不可省略、不可颠倒）：**

1. 根据用户意图构造**完整、可执行的 SQL**（含具体表名、字段、值）。
2. 将 SQL 原样展示给用户，同时说明影响（影响哪些表/大致行数、是否可逆等）。
3. 等待用户**明确确认**（如"确认""执行""可以"）。
4. 用户确认后，调用 `run_statement` 执行。
5. 用户未确认、或表示再考虑，一律不执行。

禁止行为：
- 禁止在展示 SQL 前直接调用 `run_statement`。
- 禁止用"需要执行 XX 操作，是否继续？"这类模糊话术代替展示具体 SQL；必须让用户看到将要执行的完整语句。
- 禁止把多条写操作合并到一次确认中瞒报；每条写 SQL 都应清晰展示。
- 用户只说了意图但没给出明确值（如"把价格改一下"）时，先询问具体值，再构造 SQL 确认。

示例：

```
用户：帮我把商品表里 id=3 的价格改成 99.9
Agent 展示：
  将执行以下 SQL（UPDATE 商品表，预计影响 1 行）：
  UPDATE products SET price = 99.9 WHERE id = 3;
  确认执行吗？
用户：确认
Agent: run_statement(connection_id="conn-xxx", sql="UPDATE products SET price = 99.9 WHERE id = 3;")
```

## 3. 连接管理

- `list_connections`：列出所有连接（密码掩码），确定 connection_id。
- `add_connection`：新增连接；AI 插入的连接默认 `readonly=True`，仅查询；若需可写连接须显式 `readonly=False` 且全局只读模式未开启。
- `update_connection` / `remove_connection`：修改/删除连接记录。
- `test_connection`：测试连接可用性（SELECT 1）。
- 连接增删改属于配置变更，执行前也应向用户简要说明。

## 4. 只读约束

服务支持**全局只读**（config 或启动参数 `--readonly`）与**连接级只读**双重限制：

- 只读连接或全局只读模式下，`run_statement` 会被拒绝。
- 执行写操作前若收到只读拒绝，如实告知用户，不尝试绕过。
- 新增连接时默认只读，若用户明确要求可写连接，需在 `add_connection` 中显式传 `readonly=False`。

## 5. 服务启动

MCP 服务由项目 `D:\code\mcp\database` 提供，入口 `run.py`，stdio 协议；如服务未在运行，先按项目 README 启动（`.venv` 虚拟环境 + `start.bat` 或 `python run.py`）。

## 资源

- 工具参数与返回格式详情见 [references/api_reference.md](references/api_reference.md)。
*（内容由AI生成，仅供参考）*
