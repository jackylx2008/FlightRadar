"""校验任务结果、保存价格并合并告警原因。"""
import hashlib
import json
import time
import uuid

from flows.modules.diagnostics import public_error
from flows.modules.models import Quote, Strategy, assess
from flows.modules.storage import encode


def complete(store, task_id, node, lease, quotes, error, settings):
    now = time.time()
    with store.connect() as db:
        task = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not task or task["node"] != node or task["lease"] != lease:
            raise ValueError("任务租约不属于该节点")
        if task["state"] in ("done", "failed") and task["completed"]:
            return {"duplicate": True}
        if task["state"] != "running" or task["lease_until"] < now or task["expires"] < now:
            raise ValueError("租约已失效，请重新领取任务")
        strategy_row = db.execute("SELECT * FROM strategies WHERE id=?", (task["strategy_id"],)).fetchone()
        if strategy_row["revision"] != task["revision"]:
            raise ValueError("策略已变更")
        strategy = Strategy.model_validate_json(strategy_row["body"])
        # 先解析整个批次，任何一条格式不合法都会回滚。
        parsed = [Quote.model_validate(q) for q in quotes]
        if error and parsed:
            raise ValueError("失败任务不能同时提交报价")
        payload = json.loads(task["payload"])
        for quote in parsed:
            if (quote.origin != payload["origin"] or quote.destination != payload["destination"]
                    or (quote.return_date - quote.outbound_date).days != payload["stay"]):
                raise ValueError("报价与领取的查询任务不匹配")
            status, reason = assess(quote, strategy, settings.verification_max_age_seconds)
            # 当前适配器只提供日历候选，不能通过上报标志越权升级为销售页实价。
            if payload["kind"] == "calendar" and status == "verified":
                status, reason = "pending", "日历任务不能产生销售渠道核验报价"
            quote_id = hashlib.sha256(f"{task_id}:{quote.product_id}".encode()).hexdigest()
            db.execute("INSERT OR IGNORE INTO quotes VALUES (?,?,?,?,?,?,?)",
                       (quote_id, task_id, task["strategy_id"], status, reason, quote.model_dump_json(), now))
            if status == "verified":
                plan_alert(db, quote_id, task["strategy_id"], quote, strategy, now, settings)
        db.execute("UPDATE tasks SET state=?,error=?,completed=? WHERE id=?",
                   ("failed" if error else "done", public_error(error) if error else None,
                    now, task_id))
    return {"duplicate": False, "accepted": len(parsed)}


def plan_alert(db, quote_id, strategy_id, quote, strategy, now, settings):
    key = encode([quote.origin, quote.destination, str(quote.outbound_date), str(quote.return_date),
                  quote.adults, quote.cabin, quote.baggage_requirement, quote.currency, strategy.stops])
    prior = []
    for row in db.execute("SELECT body FROM quotes WHERE strategy_id=? AND status='verified' AND id!=? "
                          "ORDER BY created DESC", (strategy_id, quote_id)):
        other = Quote.model_validate_json(row[0])
        other_key = encode([other.origin, other.destination, str(other.outbound_date), str(other.return_date),
                            other.adults, other.cabin, other.baggage_requirement, other.currency, strategy.stops])
        if key == other_key:
            prior.append(other.amount)
    record = bool(prior and quote.amount < min(prior))
    reasons = []
    if strategy.notify_target and quote.amount < strategy.target_price:
        reasons.append("目标低价")
    if strategy.notify_drop and prior and prior[0] - quote.amount >= strategy.drop_amount:
        reasons.append("大幅降价")
    if strategy.notify_record and record:
        reasons.append("历史新低")
    if not reasons:
        return
    recent = db.execute("SELECT 1 FROM notifications WHERE compare_key=? AND amount=? AND created>?",
                        (key, str(quote.amount), now - strategy.cooldown_hours * 3600)).fetchone()
    if recent and not (record and strategy.notify_record):
        return
    db.execute("INSERT INTO notifications VALUES (?,?,?,?,?,?,?,?,NULL)",
               (uuid.uuid4().hex, quote_id, strategy_id, key, str(quote.amount), encode(reasons),
                "preview" if settings.notification_dry_run else "queued", now))
