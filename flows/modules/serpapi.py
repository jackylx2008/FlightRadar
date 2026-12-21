"""原生往返日历适配器，仅返回候选，不伪造实价核验。"""
from datetime import date, datetime, timezone

import httpx

from flows.modules.diagnostics import ChannelError
from flows.modules.models import Quote, Strategy


async def calendar(client: httpx.AsyncClient, key: str, payload: dict):
    strategy = Strategy.model_validate(payload["strategy"])
    start = max(strategy.start_date, datetime.now(timezone.utc).date())
    if start > strategy.end_date:
        raise ChannelError("expired_window")
    params = {"engine": "google_flights_calendar", "api_key": key, "type": "1",
              "departure_id": payload["origin"], "arrival_id": payload["destination"],
              "date_range_start": str(start), "date_range_end": str(strategy.end_date),
              "round_trip_days": payload["stay"],
              "currency": strategy.currency, "adults": strategy.adults,
              "travel_class": {"economy": 1, "premium_economy": 2, "business": 3, "first": 4}[strategy.cabin],
              "stops": 1 if strategy.stops == 0 else 2, "hl": "zh-cn"}
    if strategy.airlines:
        params["include_airlines"] = ",".join(strategy.airlines)
    response = await client.get("https://serpapi.com/search.json", params=params)
    response.raise_for_status()
    data = response.json()
    if data.get("error"):
        raise ChannelError("provider_error")
    if not isinstance(data.get("prices"), list):
        raise ChannelError("invalid_response")
    collected = datetime.now(timezone.utc)
    quotes = []
    for row in data["prices"]:
        if not row.get("return_date") or not row.get("price"):
            continue
        outbound, inbound = date.fromisoformat(row["outbound_date"]), date.fromisoformat(row["return_date"])
        if not start <= outbound <= strategy.end_date or (inbound - outbound).days != payload["stay"]:
            continue
        quotes.append(Quote(product_id=f"calendar:{payload['origin']}:{payload['destination']}:{outbound}:{inbound}",
                            source="serpapi-calendar", origin=payload["origin"], destination=payload["destination"],
                            outbound_date=outbound, return_date=inbound, amount=row["price"],
                            adults=strategy.adults, cabin=strategy.cabin, currency=strategy.currency,
                            baggage_requirement=strategy.baggage_requirement, collected_at=collected))
    return sorted(quotes, key=lambda q: q.amount)[:strategy.top_n]
