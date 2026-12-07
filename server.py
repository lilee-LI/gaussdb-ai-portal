#!/usr/bin/env python3
"""GaussDB AI 工程与知识门户 · 零依赖服务端（Python 3 标准库 + SQLite）

特性：
- 零第三方依赖，无需 pip install，无需 Docker；
- SQLite 持久化存储（data/portal.db），支持多人并发乐观锁（revision）；
- 每次保存自动记录 audit_log 操作留痕，支持历史版本查看与一键回滚；
- 可选环境变量 PORTAL_EDIT_TOKEN 控制写权限（不设置则默认开放编辑，便于组会体验）。

启动：
    PORT=8080 python3 server.py
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "portal.db"
SEED_PATH = ROOT / "seed.json"

PORT = int(os.environ.get("PORT", "8080"))
HOST = os.environ.get("HOST", "0.0.0.0")
EDIT_TOKEN = os.environ.get("PORTAL_EDIT_TOKEN", "").strip()

DB_LOCK = threading.Lock()


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS portal_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                revision INTEGER NOT NULL,
                updated_at TEXT NOT NULL,
                updated_by TEXT NOT NULL,
                data_json TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                revision INTEGER NOT NULL,
                actor TEXT NOT NULL,
                summary TEXT NOT NULL,
                created_at TEXT NOT NULL,
                data_json TEXT NOT NULL
            )
            """
        )
        row = conn.execute("SELECT revision FROM portal_state WHERE id = 1").fetchone()
        if row is None:
            seed_text = SEED_PATH.read_text(encoding="utf-8")
            ts = now_iso()
            conn.execute(
                "INSERT INTO portal_state (id, revision, updated_at, updated_by, data_json) VALUES (1, 1, ?, 'system', ?)",
                (ts, seed_text),
            )
            conn.execute(
                "INSERT INTO audit_log (revision, actor, summary, created_at, data_json) VALUES (1, 'system', '初始化门户数据', ?, ?)",
                (ts, seed_text),
            )
        conn.commit()


def get_state() -> dict:
    with DB_LOCK, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT revision, updated_at, updated_by, data_json FROM portal_state WHERE id = 1"
        ).fetchone()
    return {
        "revision": row[0],
        "updatedAt": row[1],
        "updatedBy": row[2],
        "authRequired": bool(EDIT_TOKEN),
        "data": json.loads(row[3]),
    }


def save_state(expected_rev: int | None, data: dict, actor: str, summary: str) -> tuple[int, dict]:
    if not isinstance(data, dict) or "lanes" not in data or "kbs" not in data or "skills" not in data:
        return HTTPStatus.BAD_REQUEST, {"error": "数据结构不完整，缺少 lanes / kbs / skills"}

    with DB_LOCK, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT revision FROM portal_state WHERE id = 1").fetchone()
        cur_rev = row[0]
        if expected_rev is not None and expected_rev != cur_rev:
            return HTTPStatus.CONFLICT, {
                "error": f"检测到其他人已保存新版本（当前版本 #{cur_rev}，你的版本 #{expected_rev}），请刷新后再保存",
                "currentRevision": cur_rev,
            }
        new_rev = cur_rev + 1
        ts = now_iso()
        data["updated"] = ts[:10]
        raw = json.dumps(data, ensure_ascii=False)
        conn.execute(
            "UPDATE portal_state SET revision = ?, updated_at = ?, updated_by = ?, data_json = ? WHERE id = 1",
            (new_rev, ts, actor, raw),
        )
        conn.execute(
            "INSERT INTO audit_log (revision, actor, summary, created_at, data_json) VALUES (?, ?, ?, ?, ?)",
            (new_rev, actor, summary, ts, raw),
        )
        # 仅保留最近 200 条历史快照，防止单文件无限膨胀
        conn.execute(
            "DELETE FROM audit_log WHERE id NOT IN (SELECT id FROM audit_log ORDER BY id DESC LIMIT 200)"
        )
        conn.commit()

    return HTTPStatus.OK, {
        "ok": True,
        "revision": new_rev,
        "updatedAt": ts,
        "updatedBy": actor,
        "data": data,
    }


def list_history(limit: int = 30) -> list[dict]:
    with DB_LOCK, sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT revision, actor, summary, created_at FROM audit_log ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [
        {"revision": r[0], "actor": r[1], "summary": r[2], "createdAt": r[3]}
        for r in rows
    ]


def rollback_to(target_rev: int, actor: str) -> tuple[int, dict]:
    with DB_LOCK, sqlite3.connect(DB_PATH) as conn:
        target = conn.execute(
            "SELECT data_json FROM audit_log WHERE revision = ? ORDER BY id DESC LIMIT 1",
            (target_rev,),
        ).fetchone()
        if target is None:
            return HTTPStatus.NOT_FOUND, {"error": f"未找到历史版本 #{target_rev}"}
        cur_rev = conn.execute("SELECT revision FROM portal_state WHERE id = 1").fetchone()[0]
        new_rev = cur_rev + 1
        ts = now_iso()
        data = json.loads(target[0])
        data["updated"] = ts[:10]
        raw = json.dumps(data, ensure_ascii=False)
        summary = f"回滚至历史版本 #{target_rev}"
        conn.execute(
            "UPDATE portal_state SET revision = ?, updated_at = ?, updated_by = ?, data_json = ? WHERE id = 1",
            (new_rev, ts, actor, raw),
        )
        conn.execute(
            "INSERT INTO audit_log (revision, actor, summary, created_at, data_json) VALUES (?, ?, ?, ?, ?)",
            (new_rev, actor, summary, ts, raw),
        )
        conn.commit()
    return HTTPStatus.OK, {"ok": True, "revision": new_rev, "updatedAt": ts, "updatedBy": actor, "data": data}


class PortalHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        print(f"[{now_iso()}] {self.address_string()} - {fmt % args}", flush=True)

    def _send_json(self, status: int, payload: dict | list) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, content_type: str) -> None:
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        body = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict | None:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 5 * 1024 * 1024:
            return None
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return None

    def _check_auth(self) -> bool:
        if not EDIT_TOKEN:
            return True
        token = (self.headers.get("X-Edit-Token") or "").strip()
        return token == EDIT_TOKEN

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._send_file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
        elif path == "/api/health":
            self._send_json(HTTPStatus.OK, {"status": "ok", "time": now_iso()})
        elif path == "/api/state":
            self._send_json(HTTPStatus.OK, get_state())
        elif path == "/api/history":
            self._send_json(HTTPStatus.OK, {"items": list_history(30)})
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def do_PUT(self) -> None:
        path = urlparse(self.path).path
        if path != "/api/state":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if not self._check_auth():
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "编辑口令不正确，请在右上角设置正确的口令"})
            return
        body = self._read_json()
        if not body:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "请求体必须为合法 JSON"})
            return
        actor = str(body.get("actor") or "匿名成员").strip()[:40]
        summary = str(body.get("summary") or "更新门户数据").strip()[:120]
        expected_rev = body.get("expectedRevision")
        status, res = save_state(expected_rev, body.get("data"), actor, summary)
        self._send_json(status, res)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/rollback":
            if not self._check_auth():
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "编辑口令不正确"})
                return
            body = self._read_json() or {}
            target_rev = body.get("revision")
            if not isinstance(target_rev, int):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "缺少有效的 revision 参数"})
                return
            actor = str(body.get("actor") or "匿名成员").strip()[:40]
            status, res = rollback_to(target_rev, actor)
            self._send_json(status, res)
        else:
            self.send_error(HTTPStatus.NOT_FOUND)


def main() -> None:
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), PortalHandler)
    print(f"GaussDB AI Portal running at http://{HOST}:{PORT} (DB: {DB_PATH})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
