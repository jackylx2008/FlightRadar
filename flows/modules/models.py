"""价格与监控条件：未知值保持未知，聚合报价不自动核验。"""
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Strategy(Model):
    name: str = Field(min_length=1, max_length=80)
    origins: list[str] = Field(min_length=1, max_length=10)
    destinations: list[str] = Field(min_length=1, max_length=10)
    start_date: date
    end_date: date
    min_stay: int = Field(default=7, ge=1, le=60)
    max_stay: int = Field(default=7, ge=1, le=60)
    interval_minutes: int = Field(default=1440, ge=15)
    top_n: int = Field(default=5, ge=1, le=20)
    stops: Literal[0, 1] = 0
    airlines: list[str] = []
    transfer_airports: list[str] = []
    max_transfer_minutes: int = Field(default=360, ge=1)
    allow_airport_change: bool = False
    adults: int = Field(default=1, ge=1, le=9)
    cabin: Literal["economy", "premium_economy", "business", "first"] = "economy"
    baggage_requirement: str = Field(default="未指定", max_length=200)
    currency: Literal["CNY"] = "CNY"
    target_price: Decimal = Field(default=Decimal("2000"), gt=0)
    drop_amount: Decimal = Field(default=Decimal("300"), gt=0)
    cooldown_hours: int = Field(default=6, ge=1, le=168)
    notify_target: bool = False
    notify_drop: bool = False
    notify_record: bool = False
    enabled: bool = True

    @field_validator("origins", "destinations", "transfer_airports", "airlines")
    @classmethod
    def codes(cls, values):
        result = list(dict.fromkeys(v.strip().upper() for v in values))
        if any(not v.isascii() or not v.isalnum() or not 2 <= len(v) <= 5 for v in result):
            raise ValueError("请输入有效机场、城市或航司代码")
        return result

    @model_validator(mode="after")
    def ranges(self):
        if self.end_date < self.start_date or (self.end_date - self.start_date).days > 90:
            raise ValueError("出发日期窗必须为 0 至 90 天")
        if self.max_stay < self.min_stay:
            raise ValueError("最长停留不得小于最短停留")
        if len(self.origins) * len(self.destinations) * (self.max_stay - self.min_stay + 1) > 500:
            raise ValueError("单个策略日历任务数不得超过 500，请缩小范围")
        return self


class Segment(Model):
    origin: str
    destination: str
    departure: datetime
    arrival: datetime
    airline: str
    flight_number: str

    @model_validator(mode="after")
    def times(self):
        if self.departure.tzinfo is None or self.arrival.tzinfo is None:
            raise ValueError("航段时间必须包含时区")
        if self.arrival <= self.departure:
            raise ValueError("到达时间必须晚于起飞")
        return self


class Quote(Model):
    product_id: str = Field(min_length=1, max_length=300)
    source: str = Field(min_length=1, max_length=100)
    seller: str = Field(default="", max_length=100)
    origin: str
    destination: str
    outbound_date: date
    return_date: date
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = "CNY"
    adults: int = Field(default=1, ge=1)
    cabin: str = "economy"
    baggage: str = "未知"
    baggage_requirement: str = "未指定"
    outbound: list[Segment] = []
    inbound: list[Segment] = []
    separate_tickets: bool | None = None
    roundtrip_confirmed: bool = False
    mandatory_fees_confirmed: bool = False
    payment_confirmed: bool = False
    public_fare: bool = False
    evidence: str = Field(default="", max_length=2000)
    collected_at: datetime
    verified_at: datetime | None = None

    @model_validator(mode="after")
    def chronology(self):
        if self.return_date <= self.outbound_date:
            raise ValueError("返程日期必须晚于去程")
        for value in (self.collected_at, self.verified_at):
            if value is not None and value.tzinfo is None:
                raise ValueError("采集和核验时间必须包含时区")
        if self.verified_at and self.verified_at < self.collected_at:
            raise ValueError("核验时间不得早于采集时间")
        return self


def assess(quote: Quote, strategy: Strategy, max_age_seconds: int = 1800) -> tuple[str, str]:
    if quote.separate_tickets is True:
        return "rejected", "独立机票或拆票产品"
    if (quote.origin not in strategy.origins or quote.destination not in strategy.destinations
            or not strategy.start_date <= quote.outbound_date <= strategy.end_date
            or not strategy.min_stay <= (quote.return_date - quote.outbound_date).days <= strategy.max_stay
            or quote.adults != strategy.adults or quote.cabin != strategy.cabin
            or quote.currency != strategy.currency or quote.baggage_requirement != strategy.baggage_requirement):
        return "rejected", "报价与监控比较条件不一致"
    if not (quote.separate_tickets is False and quote.roundtrip_confirmed
            and quote.mandatory_fees_confirmed and quote.payment_confirmed and quote.public_fare
            and quote.evidence and quote.seller and quote.verified_at):
        return "pending", "产品性质、全费用或销售渠道证据待核验"
    age = (datetime.now(timezone.utc) - quote.verified_at).total_seconds()
    if age < -300 or age > max_age_seconds:
        return "pending", "核验时间已过期或节点时钟异常"
    for segments, expected in ((quote.outbound, quote.outbound_date), (quote.inbound, quote.return_date)):
        if not segments:
            return "pending", "缺少完整双程航段"
        if segments[0].departure.date() != expected:
            return "rejected", "航段日期不匹配"
        if len(segments) - 1 != strategy.stops:
            return "rejected", "中转次数不符合策略"
        for segment in segments:
            if strategy.airlines and segment.airline not in strategy.airlines:
                return "rejected", "航司不符合策略"
        for first, second in zip(segments, segments[1:]):
            wait = (second.departure - first.arrival).total_seconds() / 60
            if wait < 0 or wait > strategy.max_transfer_minutes:
                return "rejected", "转机时长不符合策略"
            if (strategy.transfer_airports and
                    (first.destination not in strategy.transfer_airports
                     or second.origin not in strategy.transfer_airports)):
                return "rejected", "中转机场不符合策略"
            if first.destination != second.origin and not strategy.allow_airport_change:
                return "rejected", "涉及跨机场换乘"
    if (quote.outbound[0].origin != quote.origin or quote.outbound[-1].destination != quote.destination
            or quote.inbound[0].origin != quote.destination or quote.inbound[-1].destination != quote.origin):
        return "pending", "实际机场与查询城市需映射核对"
    if quote.inbound[0].departure <= quote.outbound[-1].arrival:
        return "rejected", "去回程时间重叠"
    return "verified", "同一往返产品及全部必付费用已确认"
