from decimal import Decimal

import pytest
from pydantic import ValidationError

from flows.modules.models import Quote, Strategy, assess
from flows.workflows.results import plan_alert


def test_complete_roundtrip_is_verified(strategy, quote):
    assert assess(quote, strategy)[0] == "verified"


@pytest.mark.parametrize("changes,status", [
    ({"separate_tickets": True}, "rejected"),
    ({"separate_tickets": None}, "pending"),
    ({"roundtrip_confirmed": False}, "pending"),
    ({"mandatory_fees_confirmed": False}, "pending"),
    ({"payment_confirmed": False}, "pending"),
    ({"evidence": ""}, "pending"),
    ({"public_fare": False}, "pending"),
    ({"outbound": []}, "pending"),
    ({"inbound": []}, "pending"),
    ({"currency": "USD"}, "rejected"),
    ({"adults": 2}, "rejected"),
    ({"baggage_requirement": "1PC"}, "rejected"),
])
def test_unconfirmed_or_mismatched_never_verified(strategy, quote, changes, status):
    quote = quote.model_copy(update=changes)
    assert assess(quote, strategy)[0] == status


def test_unknown_fees_are_not_zero(strategy, quote):
    raw = quote.model_dump(mode="json")
    raw.pop("mandatory_fees_confirmed")
    assert assess(Quote.model_validate(raw), strategy)[0] == "pending"


def test_naive_times_invalid(quote):
    raw = quote.model_dump(mode="json")
    raw["outbound"][0]["departure"] = "2027-02-01T08:00:00"
    with pytest.raises(ValidationError):
        Quote.model_validate(raw)


def test_bad_date_window(strategy):
    with pytest.raises(ValidationError):
        Strategy.model_validate(strategy.model_dump() | {"end_date": "2027-01-01"})


def test_airport_change_requires_permission(strategy, quote):
    strategy.stops = 1
    strategy.transfer_airports = ["ICN", "GMP"]
    quote.outbound = [
        quote.outbound[0].model_copy(update={"destination": "ICN"}),
        quote.outbound[0].model_copy(update={"origin": "GMP", "departure": quote.outbound[0].arrival,
                                           "arrival": quote.outbound[0].arrival.replace(hour=15)}),
    ]
    assert "跨机场" in assess(quote, strategy)[1]


def test_alert_merge_and_cooldown_new_low(store, strategy, quote, context):
    strategy.notify_target = strategy.notify_record = strategy.notify_drop = True
    strategy_id = store.save_strategy(strategy)
    with store.connect() as db:
        # 历史价格必须与同一日期、人数、行李条件相匹配。
        old = quote.model_copy(update={"amount": Decimal(2400)})
        db.execute("INSERT INTO quotes VALUES (?,?,?,?,?,?,?)",
                   ("old", "task", strategy_id, "verified", "test", old.model_dump_json(), 1))
        plan_alert(db, "q1", strategy_id, quote, strategy, 100, context.settings)
        reasons = db.execute("SELECT reasons FROM notifications").fetchone()[0]
        assert all(reason in reasons for reason in ("目标低价", "大幅降价", "历史新低"))
        assert db.execute("SELECT state FROM notifications").fetchone()[0] == "preview"
        db.execute("INSERT INTO quotes VALUES (?,?,?,?,?,?,?)",
                   ("q1", "task", strategy_id, "verified", "test", quote.model_dump_json(), 100))
        plan_alert(db, "q2", strategy_id, quote, strategy, 101, context.settings)
        assert db.execute("SELECT count(*) FROM notifications").fetchone()[0] == 1
        lower = quote.model_copy(update={"amount": Decimal(1700)})
        plan_alert(db, "q3", strategy_id, lower, strategy, 102, context.settings)
        assert db.execute("SELECT count(*) FROM notifications").fetchone()[0] == 2


def test_stale_verification_not_a_live_price(strategy, quote):
    from datetime import timedelta
    quote.verified_at -= timedelta(hours=1)
    assert assess(quote, strategy)[0] == "pending"


def test_known_baggage_not_a_new_requirement(strategy, quote):
    quote.baggage = "免费托运 1PC"
    assert assess(quote, strategy)[0] == "verified"
