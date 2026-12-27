"""正式日历查询入口。诊断探针不参与调度。"""
from collections.abc import Awaitable, Callable

import httpx

from flows.modules.models import Quote

CalendarQuery = Callable[[httpx.AsyncClient, dict], Awaitable[list[Quote]]]
calendar_queries: dict[str, CalendarQuery] = {}
