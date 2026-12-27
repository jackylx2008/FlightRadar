from datetime import datetime, timezone

import pytest

from flows.modules.channels import calendar_queries
from flows.modules.config_loader import Context, Settings
from flows.modules.models import Quote, Strategy
from flows.modules.storage import Store


@pytest.fixture
def context(tmp_path, monkeypatch):
    async def query(client, payload):
        return []

    monkeypatch.setitem(calendar_queries, "sample", query)
    return Context(tmp_path, Settings(database=tmp_path / "test.sqlite3", api_token="test-token"))


@pytest.fixture
def store(context):
    return Store(context.settings.database)


@pytest.fixture
def strategy():
    return Strategy(name="测试往返", origins=["PEK"], destinations=["HND"],
                    start_date="2027-02-01", end_date="2027-02-28")


@pytest.fixture
def quote():
    now = datetime.now(timezone.utc)
    return Quote(product_id="test-roundtrip", source="test", seller="test-airline",
                 origin="PEK", destination="HND", outbound_date="2027-02-01", return_date="2027-02-08",
                 amount="1800.00", collected_at=now, verified_at=now,
                 separate_tickets=False, roundtrip_confirmed=True, mandatory_fees_confirmed=True,
                 payment_confirmed=True, public_fare=True, evidence="测试销售页证据：同一往返产品且全费用已含",
                 outbound=[dict(origin="PEK", destination="HND", departure="2027-02-01T08:00:00+08:00",
                                arrival="2027-02-01T12:00:00+09:00", airline="CA", flight_number="CA001")],
                 inbound=[dict(origin="HND", destination="PEK", departure="2027-02-08T13:00:00+09:00",
                               arrival="2027-02-08T16:00:00+08:00", airline="CA", flight_number="CA002")])
