"""端到端冒烟测试：启动服务 -> REST 全流程 -> MCP 层只读约束 -> 退出。"""
import json
import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
PORT = 8899
BASE = f"http://127.0.0.1:{PORT}"


def http(method, path, body=None):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode() or "{}")


def main():
    proc = subprocess.Popen(
        [PY, "run.py", "--web-port", str(PORT)],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(30):
            try:
                _, cfg = http("GET", "/api/config")
                break
            except Exception:
                time.sleep(0.5)
        else:
            print("FAIL: server not ready"); return 1
        assert cfg["readonly"] is False, cfg

        # 1. 新增只读 SQLite 连接
        st, rec = http("POST", "/api/connections", {
            "name": "smoke-sqlite", "jdbc_url": "jdbc:sqlite:" + os.path.join(ROOT, "data", "smoke.db"),
            "driver_type": "sqlite", "readonly": True,
        })
        assert st == 200, (st, rec)
        cid = rec["id"]
        assert rec["password"] == "********", rec

        # 2. 查询
        st, q = http("POST", f"/api/connections/{cid}/query", {"sql": "SELECT 1 AS ok"})
        assert st == 200 and q["rows"][0][0] == 1, (st, q)

        # 3. 只读连接上写 SQL 应被 403 拒绝
        st, q = http("POST", f"/api/connections/{cid}/query", {"sql": "CREATE TABLE t(id INTEGER)"})
        assert st == 403, (st, q)

        # 4. 列表与测试
        st, lst = http("GET", "/api/connections")
        assert st == 200 and any(x["id"] == cid for x in lst), lst
        st, t = http("POST", f"/api/connections/{cid}/test")
        assert st == 200 and t["ok"] is True, (st, t)

        # 5. 更新为可写后再执行写 SQL
        st, _ = http("PUT", f"/api/connections/{cid}", {"readonly": False})
        assert st == 200, st
        tname = "t_" + os.urandom(4).hex()
        st, q = http("POST", f"/api/connections/{cid}/query", {"sql": f"CREATE TABLE {tname}(id INTEGER)"})
        assert st == 200, (st, q)
        st, q = http("POST", f"/api/connections/{cid}/query", {"sql": f"SELECT COUNT(*) AS n FROM {tname}"})
        assert st == 200 and q["rows"][0][0] == 0, (st, q)

        # 6. MCP 层只读约束（直接函数级验证）
        sys.path.insert(0, ROOT)
        from mcp_database.config import Settings
        from mcp_database.connection_store import ConnectionStore
        from mcp_database.db_engine import run_statement
        settings = Settings.load()
        store = ConnectionStore(settings)
        rec_full = store.get(cid, include_password=True)
        settings.readonly = True
        try:
            run_statement(rec_full, settings, f"DELETE FROM {tname}")
            print("FAIL: global readonly not enforced"); return 1
        except PermissionError:
            pass
        settings.readonly = False
        rec_full["readonly"] = True
        try:
            run_statement(rec_full, settings, f"DELETE FROM {tname}")
            print("FAIL: connection readonly not enforced"); return 1
        except PermissionError:
            pass
        print("OK: MCP readonly policy enforced")

        # 7. 清理
        st, _ = http("DELETE", f"/api/connections/{cid}")
        assert st == 200, st
        print("ALL SMOKE TESTS PASSED")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
