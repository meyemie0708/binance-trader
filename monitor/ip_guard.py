import requests
from utils.logger import logger

_current_ip: str | None = None
_IP_SOURCES = [
    "https://api.ipify.org",
    "https://checkip.amazonaws.com",
    "https://ifconfig.me/ip",
]


def _fetch_public_ip() -> str | None:
    for url in _IP_SOURCES:
        try:
            resp = requests.get(url, timeout=5)
            ip = resp.text.strip()
            if ip:
                return ip
        except Exception:
            continue
    return None


def check_ip_change() -> None:
    """
    检查公网 IP 是否发生变化。
    首次调用记录基准 IP；后续调用若 IP 变化则触发 ERROR 告警。
    """
    global _current_ip
    from utils.notifier import send_ip_changed

    ip = _fetch_public_ip()
    if ip is None:
        logger.warning("[ip_guard] 无法获取公网 IP，跳过本次检查")
        return

    if _current_ip is None:
        _current_ip = ip
        logger.info(f"[ip_guard] 当前公网 IP: {ip}")
        return

    if ip != _current_ip:
        old_ip = _current_ip
        _current_ip = ip
        logger.error(f"[ip_guard] 公网 IP 已变更！{old_ip} → {ip}，币安白名单 IP 可能失效")
        send_ip_changed(old_ip, ip)
