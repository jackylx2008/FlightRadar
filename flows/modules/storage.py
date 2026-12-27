"""仅中心进程访问的 SQLite 存储，原子租约和结果幂等。"""
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from flows.modules.channels import calendar_queries
from flows.modules.models import Strategy


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS strategies (
                    id TEXT PRIMARY KEY, body TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
                    next_run REAL NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS nodes (
                    id TEXT PRIMARY KEY, heartbeat REAL NOT NULL, channels TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY, strategy_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    payload TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued',
                    created REAL NOT NULL, expires REAL NOT NULL, node TEXT, lease TEXT,
                    lease_until REAL, attempts INTEGER NOT NULL DEFAULT 0,
                    error TEXT, completed REAL);
                CREATE INDEX IF NOT EXISTS task_queue ON tasks(state, created);
                CREATE TABLE IF NOT EXISTS quotes (
                    id TEXT PRIMARY KEY, task_id TEXT NOT NULL, strategy_id TEXT NOT NULL,
                    status TEXT NOT NULL, reason TEXT NOT NULL, body TEXT NOT NULL, created REAL NOT NULL,
                    UNIQUE(task_id, id));
                CREATE TABLE IF NOT EXISTS notifications (
                    id TEXT PRIMARY KEY, quote_id TEXT NOT NULL UNIQUE, strategy_id TEXT NOT NULL,
                    compare_key TEXT NOT NULL, amount TEXT NOT NULL, reasons TEXT NOT NULL,
                    state TEXT NOT NULL, created REAL NOT NULL, error TEXT);
                CREATE TABLE IF NOT EXISTS usage (month TEXT PRIMARY KEY, requests INTEGER NOT NULL);
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def strategies(self):
        with self.connect() as db:
            return [dict(row) | {"body": json.loads(row["body"])}
                    for row in db.execute("SELECT * FROM strategies ORDER BY rowid DESC")]

    def save_strategy(self, strategy: Strategy, strategy_id=None):
        strategy_id = strategy_id or uuid.uuid4().hex
        with self.connect() as db:
            db.execute("""INSERT INTO strategies(id, body) VALUES (?,?)
                ON CONFLICT(id) DO UPDATE SET body=excluded.body, revision=revision+1, next_run=0""",
                       (strategy_id, strategy.model_dump_json()))
            db.execute("UPDATE tasks SET state='cancelled',error='策略已更新' "
                       "WHERE strategy_id=? AND state IN ('queued','running')", (strategy_id,))
        return strategy_id

    def enqueue(self, strategy_id, settings, manual=False):
        if not calendar_queries:
            return []
        now = time.time()
        with self.connect() as db:
            row = db.execute("SELECT * FROM strategies WHERE id=?", (strategy_id,)).fetchone()
            if not row:
                raise ValueError("策略不存在")
            strategy = Strategy.model_validate_json(row["body"])
            if strategy.end_date < datetime.now(timezone.utc).date():
                return []
            if not strategy.enabled or (not manual and row["next_run"] > now):
                return []
            if db.execute("SELECT 1 FROM tasks WHERE strategy_id=? AND state IN ('queued','running')",
                          (strategy_id,)).fetchone():
                return []
            ids = []
            for origin in strategy.origins:
                for destination in strategy.destinations:
                    for stay in range(strategy.min_stay, strategy.max_stay + 1):
                        task_id = uuid.uuid4().hex
                        payload = {"channel": next(iter(calendar_queries)), "kind": "calendar", "origin": origin,
                                   "destination": destination, "stay": stay,
                                   "strategy": strategy.model_dump(mode="json")}
                        db.execute("INSERT INTO tasks(id,strategy_id,revision,payload,created,expires) "
                                   "VALUES (?,?,?,?,?,?)", (task_id, strategy_id, row["revision"],
                                   encode(payload), now, now + settings.task_ttl_seconds))
                        ids.append(task_id)
            db.execute("UPDATE strategies SET next_run=? WHERE id=?",
                       (now + strategy.interval_minutes * 60, strategy_id))
            return ids

    def heartbeat(self, node, channels):
        with self.connect() as db:
            db.execute("INSERT INTO nodes VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET "
                       "heartbeat=excluded.heartbeat,channels=excluded.channels",
                       (node, time.time(), encode(channels)))

    def reap(self, settings):
        now = time.time()
        with self.connect() as db:
            db.execute("UPDATE tasks SET state='expired',error='任务已过期' "
                       "WHERE state IN ('queued','running') AND expires<=?", (now,))
            db.execute("UPDATE tasks SET state=CASE WHEN attempts>=? THEN 'failed' ELSE 'queued' END, "
                       "error='执行租约超时' WHERE state='running' AND lease_until<=?",
                       (settings.max_attempts, now))

    def claim(self, node, settings):
        if not calendar_queries:
            return None
        self.reap(settings)
        now = time.time()
        with self.connect() as db:
            info = db.execute("SELECT * FROM nodes WHERE id=?", (node,)).fetchone()
            if not info or info["heartbeat"] < now - settings.offline_seconds:
                return None
            for row in db.execute("SELECT * FROM tasks WHERE state='queued' ORDER BY created"):
                payload = json.loads(row["payload"])
                if payload["channel"] not in calendar_queries or payload["channel"] not in json.loads(info["channels"]):
                    continue
                lease = uuid.uuid4().hex
                db.execute("UPDATE tasks SET state='running',node=?,lease=?,lease_until=?,attempts=attempts+1 "
                           "WHERE id=?", (node, lease, now + settings.lease_seconds, row["id"]))
                return {"id": row["id"], "lease": lease, "payload": payload}
        return None

    def retry_task(self, task_id, settings):
        """只重试当前策略版本的失败任务，重复点击不重复排队。"""
        now = time.time()
        with self.connect() as db:
            task = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not task:
                raise ValueError("任务不存在")
            if task["state"] not in ("failed", "expired"):
                raise ValueError("只能重试失败或过期任务")
            if json.loads(task["payload"])["channel"] not in calendar_queries:
                raise ValueError("该任务的采集渠道不可用")
            row = db.execute("SELECT * FROM strategies WHERE id=?", (task["strategy_id"],)).fetchone()
            strategy = Strategy.model_validate_json(row["body"])
            if row["revision"] != task["revision"] or not strategy.enabled:
                raise ValueError("策略已更新或暂停，请从策略页面重新查询")
            if strategy.end_date < datetime.now(timezone.utc).date():
                raise ValueError("监控日期已过期，请修改日期后重新查询")
            db.execute("UPDATE tasks SET state='queued', created=?, expires=?, attempts=0, "
                       "node=NULL,lease=NULL,lease_until=NULL,error=NULL,completed=NULL WHERE id=?",
                       (now, now + settings.task_ttl_seconds, task_id))
        return {"id": task_id, "state": "queued"}

    def reserve_request(self, limit):
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO usage VALUES (?,0)", (month,))
            used = db.execute("SELECT requests FROM usage WHERE month=?", (month,)).fetchone()[0]
            if used >= limit:
                return False
            db.execute("UPDATE usage SET requests=requests+1 WHERE month=?", (month,))
            return True

    def snapshot(self, offline_seconds):
        with self.connect() as db:
            def records(sql):
                return [dict(row) for row in db.execute(sql)]
            nodes = records("SELECT * FROM nodes")
            for node in nodes:
                node["online"] = node["heartbeat"] > time.time() - offline_seconds
            tasks = records("SELECT id,strategy_id,revision,payload,state,created,node,attempts,error,completed "
                            "FROM tasks ORDER BY created DESC LIMIT 200")
            for task in tasks:
                payload = json.loads(task.pop("payload"))
                task["query"] = {key: payload[key] for key in ("origin", "destination", "stay", "kind", "channel")}
                task["query"]["start_date"] = payload["strategy"]["start_date"]
                task["query"]["end_date"] = payload["strategy"]["end_date"]
            return {"nodes": nodes,
                    "task_counts": {r[0]: r[1] for r in db.execute("SELECT state,count(*) FROM tasks GROUP BY state")},
                    "tasks": tasks,
                    "quotes": [row | {"body": json.loads(row["body"])} for row in records(
                        "SELECT * FROM quotes ORDER BY created DESC LIMIT 300")],
                    "notifications": records("SELECT * FROM notifications ORDER BY created DESC LIMIT 100"),
                    "usage": records("SELECT * FROM usage")}
