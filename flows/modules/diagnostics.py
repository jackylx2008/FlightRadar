"""可公开的渠道失败分类，不持久化带密钥的 URL 或异常正文。"""
import httpx

ERROR_MESSAGES = {
    "budget_exhausted": "本月查询预算已用尽，请调整预算或等待下月",
    "provider_auth": "渠道密钥无效或未授权，请检查采集节点配置",
    "provider_rate_limit": "渠道请求过于频繁或额度不足，请稍后重试",
    "provider_access": "渠道拒绝访问，请检查网络和账号权限",
    "provider_unavailable": "渠道服务暂时不可用，请稍后重试",
    "query_timeout": "渠道查询超时，请检查采集节点网络",
    "network_error": "采集节点无法连接渠道，请检查网络",
    "invalid_response": "渠道数据格式变化或缺少关键字段，需检查适配器",
    "expired_window": "出发日期窗已过期，请修改监控日期",
    "provider_error": "渠道返回查询错误，请检查账号、额度和查询参数",
    "query_failed": "渠道查询失败，请检查采集节点配置及运行日志",
}


class ChannelError(ValueError):
    """只携带公开错误代码。"""


def classify_failure(exc: Exception) -> str:
    if isinstance(exc, ChannelError):
        return str(exc) if str(exc) in ERROR_MESSAGES else "query_failed"
    if isinstance(exc, httpx.TimeoutException):
        return "query_timeout"
    if isinstance(exc, httpx.HTTPStatusError):
        return {401: "provider_auth", 403: "provider_access", 429: "provider_rate_limit"}.get(
            exc.response.status_code, "provider_unavailable")
    if isinstance(exc, httpx.RequestError):
        return "network_error"
    if isinstance(exc, (ValueError, KeyError, TypeError)):
        return "invalid_response"
    return "query_failed"


def public_error(code: str) -> str:
    return ERROR_MESSAGES.get(code, ERROR_MESSAGES["query_failed"])
