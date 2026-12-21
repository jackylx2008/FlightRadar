from concurrent.futures import ThreadPoolExecutor

import pytest

from flows.workflows.results import complete


def prepare(store, strategy, settings):
    sid = store.save_strategy(strategy)
    store.enqueue(sid, settings, manual=True)
    store.heartbeat("node-a", ["serpapi"])
    return sid, store.claim("node-a", settings)


def test_result_replay_is_idempotent(store, strategy, quote, context):
    _, task = prepare(store, strategy, context.settings)
    args = (store, task["id"], "node-a", task["lease"], [quote.model_dump(mode="json")], None, context.settings)
    assert complete(*args)["accepted"] == 1
    assert complete(*args)["duplicate"]
    snapshot = store.snapshot(60)
    assert len(snapshot["quotes"]) == 1
    assert snapshot["quotes"][0]["status"] == "pending"  # 日历不能上报实价
    assert snapshot["notifications"] == []


def test_lease_exclusive_across_nodes(store, strategy, context):
    sid = store.save_strategy(strategy)
    assert len(store.enqueue(sid, context.settings, manual=True)) == 1
    for node in ("node-a", "node-b"):
        store.heartbeat(node, ["serpapi"])
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda node: store.claim(node, context.settings), ["node-a", "node-b"]))
    assert sum(result is not None for result in results) == 1


def test_expired_lease_requeued_and_old_result_rejected(store, strategy, context):
    _, task = prepare(store, strategy, context.settings)
    with store.connect() as db:
        db.execute("UPDATE tasks SET lease_until=0 WHERE id=?", (task["id"],))
    replacement = store.claim("node-a", context.settings)
    assert replacement["id"] == task["id"]
    assert replacement["lease"] != task["lease"]
    with pytest.raises(ValueError, match="租约"):
        complete(store, task["id"], "node-a", task["lease"], [], None, context.settings)


def test_strategy_edit_cancels_inflight(store, strategy, context):
    sid, task = prepare(store, strategy, context.settings)
    strategy.enabled = False
    store.save_strategy(strategy, sid)
    with pytest.raises(ValueError):
        complete(store, task["id"], "node-a", task["lease"], [], None, context.settings)
    assert not store.enqueue(sid, context.settings, manual=True)


def test_lease_attempt_limit_and_task_expiry(store, strategy, context):
    _, task = prepare(store, strategy, context.settings)
    with store.connect() as db:
        db.execute("UPDATE tasks SET lease_until=0, attempts=?", (context.settings.max_attempts,))
    store.reap(context.settings)
    assert store.snapshot(60)["tasks"][0]["state"] == "failed"


def test_unknown_channel_stays_waiting(store, strategy, context):
    sid = store.save_strategy(strategy)
    store.enqueue(sid, context.settings)
    store.heartbeat("no-key", [])
    assert store.claim("no-key", context.settings) is None


def test_budget_atomic_limit(store):
    with ThreadPoolExecutor(4) as pool:
        reservations = list(pool.map(lambda _: store.reserve_request(3), range(12)))
    assert sum(reservations) == 3


def test_batch_invalid_rolls_back(store, strategy, quote, context):
    _, task = prepare(store, strategy, context.settings)
    with pytest.raises(ValueError):
        complete(store, task["id"], "node-a", task["lease"],
                 [quote.model_dump(mode="json"), {"amount": -1}], None, context.settings)
    assert store.snapshot(60)["quotes"] == []


def test_result_must_match_claimed_airport_pair(store, strategy, quote, context):
    strategy.origins = ["PEK", "PKX"]
    _, task = prepare(store, strategy, context.settings)
    quote.origin = "PKX" if task["payload"]["origin"] == "PEK" else "PEK"
    with pytest.raises(ValueError, match="查询任务不匹配"):
        complete(store, task["id"], "node-a", task["lease"], [quote.model_dump(mode="json")], None, context.settings)
    assert not store.snapshot(60)["quotes"]
