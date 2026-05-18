"""
告警分级：
  一级 ERROR   — 影响资金安全的关键故障（开仓失败、止损挂单失败、无法获取实盘 API）
  二级 WARNING — 网络抖动等可自恢复问题（接口超时）
  INFO         — 自动修复成功的通知（止损补挂成功等），无冷却限制
路由规则：TESTNET=True → WEBHOOK_URL_TEST；TESTNET=False → WEBHOOK_URL_PROD
"""
import time
import requests
from config import settings
from utils.logger import logger

_last_sent: dict[str, float] = {}
_COOLDOWN_ERROR   = 900   # 一级 ERROR：15 分钟
_COOLDOWN_WARNING = 1800  # 二级 WARNING：30 分钟

_ENV_TAG = "[模拟盘]" if settings.TESTNET else "[实盘]"


def _get_url() -> str:
    """告警机器人（系统异常、日报）。"""
    return settings.WEBHOOK_URL_TEST if settings.TESTNET else settings.WEBHOOK_URL_PROD


def _get_trade_url() -> str:
    """交易机器人（开仓、平仓、追踪止盈）。"""
    return settings.TRADE_WEBHOOK_URL_TEST if settings.TESTNET else settings.TRADE_WEBHOOK_URL_PROD


def _should_send(key: str, cooldown: int) -> bool:
    now = time.time()
    if now - _last_sent.get(key, 0) >= cooldown:
        _last_sent[key] = now
        return True
    return False


def _post(text: str) -> None:
    """发送到告警机器人。"""
    url = _get_url()
    if not url:
        return
    try:
        resp = requests.post(
            url,
            json={"msg_type": "text", "content": {"text": text}},
            timeout=5,
        )
        resp.raise_for_status()
    except Exception as e:
        logger.warning(f"[notifier] 告警发送失败（静默）: {e}")


def _post_trade(text: str) -> None:
    """发送到交易机器人。"""
    url = _get_trade_url()
    if not url:
        return
    try:
        resp = requests.post(
            url,
            json={"msg_type": "text", "content": {"text": text}},
            timeout=5,
        )
        resp.raise_for_status()
    except Exception as e:
        logger.warning(f"[notifier] 交易通知发送失败（静默）: {e}")


# ── 一级告警 ERROR ──────────────────────────────────────────────────

def send_order_failed(symbol: str, side: str, action: str, reason: str) -> None:
    """市价开仓 / 平仓失败。"""
    key = f"order_failed_{symbol}_{action}"
    if not _should_send(key, _COOLDOWN_ERROR):
        return
    action_cn = {"open": "开仓", "close": "平仓"}.get(action, action)
    _post(
        f"【一级告警】{_ENV_TAG}\n"
        f"{action_cn}失败 | {symbol} {side}\n"
        f"原因：{reason}"
    )


def send_sl_order_failed(symbol: str, side: str, reason: str) -> None:
    """止损/止盈挂单失败（开仓后无法保护仓位）。"""
    key = f"sl_order_failed_{symbol}"
    if not _should_send(key, _COOLDOWN_ERROR):
        return
    _post(
        f"【一级告警】{_ENV_TAG}\n"
        f"止损挂单失败 | {symbol} {side}，已尝试强制平仓\n"
        f"原因：{reason}"
    )


def send_no_sl_alert(symbol: str, side: str) -> None:
    """持仓无止损保护且补挂失败。"""
    key = f"no_sl_{symbol}"
    if not _should_send(key, _COOLDOWN_ERROR):
        return
    _post(
        f"【一级告警】{_ENV_TAG}\n"
        f"止损补挂失败 | {symbol} {side} 仓位无止损保护\n"
        f"请立即手动处理"
    )


def send_deep_loss_closed(symbol: str, side: str) -> None:
    """止损价已被市价穿越，系统已尝试强制平仓。"""
    key = f"deep_loss_closed_{symbol}"
    if not _should_send(key, _COOLDOWN_ERROR):
        return
    _post(
        f"【一级告警】{_ENV_TAG}\n"
        f"止损价已被市价穿越 | {symbol} {side}\n"
        f"系统已尝试立即市价平仓，请确认账户持仓和成交记录"
    )


def send_api_error(api_name: str, error: str) -> None:
    """关键 API 调用失败（非超时）。"""
    key = f"api_error_{api_name}"
    if not _should_send(key, _COOLDOWN_ERROR):
        return
    _post(
        f"【一级告警】{_ENV_TAG}\n"
        f"API 调用失败 | {api_name}\n"
        f"原因：{error}"
    )


def send_ip_changed(old_ip: str, new_ip: str) -> None:
    """公网 IP 变更告警（实盘白名单可能失效）。"""
    if not _should_send("ip_changed", _COOLDOWN_ERROR):
        return
    _post(
        f"【一级告警】{_ENV_TAG}\n"
        f"⚠️ 公网 IP 已变更，币安 API 白名单可能失效！\n"
        f"原 IP：{old_ip}\n"
        f"新 IP：{new_ip}\n"
        f"请立即前往币安后台更新 API 白名单，否则开仓/平仓指令将被拒绝"
    )


# ── INFO 通知（无冷却，每次成功都发）──────────────────────────────────

def send_sl_recovered(symbol: str, side: str, sl_price: float) -> None:
    """止损补挂成功通知。"""
    _post(
        f"【INFO】{_ENV_TAG}\n"
        f"止损补挂成功 | {symbol} {side}\n"
        f"止损价：{sl_price:.6f}"
    )


def send_position_opened(symbol: str, side: str, entry: float, qty: float,
                         sl_price: float, risk_mode: str, exit_desc: str) -> None:
    """开仓成功通知 → 交易机器人。"""
    direction = "多" if side == "LONG" else "空"
    _post_trade(
        f"【开仓】{_ENV_TAG}\n"
        f"币种：{symbol}  方向：{direction}\n"
        f"入场价：{entry:.6f}  数量：{qty}\n"
        f"止损价：{sl_price:.6f}\n"
        f"风控模式：{risk_mode}\n"
        f"出场计划：{exit_desc}"
    )


def send_position_added(symbol: str, side: str, new_entry: float, new_qty: float,
                        sl_price: float, risk_mode: str, exit_desc: str) -> None:
    """滚仓加仓通知 → 交易机器人。"""
    direction = "多" if side == "LONG" else "空"
    _post_trade(
        f"【滚仓加仓】{_ENV_TAG}\n"
        f"币种：{symbol}  方向：{direction}\n"
        f"新均价：{new_entry:.6f}  新总量：{new_qty}\n"
        f"止损价：{sl_price:.6f}\n"
        f"风控模式：{risk_mode}\n"
        f"出场计划：{exit_desc}"
    )


def send_position_closed(symbol: str, side: str, entry: float, close_price: float,
                         pnl: float, close_type: str) -> None:
    """
    平仓通知 → 交易机器人。
    close_type: '追踪止盈' | '固定止盈' | '止损' | '信号反转'
    5 分钟去重：position_watch 和主循环都可能检测到同一笔平仓，只发一次。
    """
    if not _should_send(f"position_closed_{symbol}_{side}", 300):
        return
    direction = "多" if side == "LONG" else "空"
    pnl_pct = (close_price - entry) / entry * 100 if side == "LONG" \
              else (entry - close_price) / entry * 100
    _post_trade(
        f"【{close_type}】{_ENV_TAG}\n"
        f"币种：{symbol}  方向：{direction}\n"
        f"成本价：{entry:.6f}\n"
        f"平仓价：{close_price:.6f}  ({'+' if pnl_pct >= 0 else ''}{pnl_pct:.2f}%)\n"
        f"收益额：{'+' if pnl >= 0 else ''}{pnl:.4f} USDT"
    )


def send_daily_report(wallet: float, yesterday_pnl: float, yesterday_pct: float,
                      total_pnl: float) -> None:
    """每日 9:00 日报。"""
    _post(
        f"【日报】{_ENV_TAG}\n"
        f"当前本金：{wallet:.2f} USDT\n"
        f"昨日收益：{'+' if yesterday_pnl >= 0 else ''}{yesterday_pnl:.2f} USDT"
        f"  ({'+' if yesterday_pct >= 0 else ''}{yesterday_pct:.2f}%)\n"
        f"累计收益：{'+' if total_pnl >= 0 else ''}{total_pnl:.2f} USDT"
    )


def send_funding_rate_alert(symbol: str, side: str, funding_rate: float, threshold: float) -> None:
    """资金费率过高/过低，有效信号被过滤。30 分钟冷却防刷屏。"""
    if not _should_send(f"funding_{symbol}_{side}", _COOLDOWN_WARNING):
        return
    direction = "多" if side == "LONG" else "空"
    _post(
        f"【INFO】{_ENV_TAG}\n"
        f"资金费率过滤 | {symbol} {direction}\n"
        f"当前费率：{funding_rate:.4%}  阈值：{threshold:.4%}\n"
        f"信号有效但持仓成本过高，已跳过开仓"
    )


def send_tp_recovered(symbol: str, side: str, activation_price: float) -> None:
    """止盈补挂成功通知。"""
    _post(
        f"【INFO】{_ENV_TAG}\n"
        f"止盈补挂成功 | {symbol} {side}\n"
        f"激活价：{activation_price:.6f}"
    )


def send_tp_upgraded(symbol: str, side: str, mark: float, activation_price: float) -> None:
    """待激活追踪止盈升级为即时追踪通知 → 交易机器人。"""
    direction = "多" if side == "LONG" else "空"
    _post_trade(
        f"【止盈升级】{_ENV_TAG}\n"
        f"币种：{symbol}  方向：{direction}\n"
        f"当前价：{mark:.6f}  激活线：{activation_price:.6f}\n"
        f"已切换为即时追踪止盈"
    )


# ── 二级告警 WARNING ────────────────────────────────────────────────

def send_timeout_alert(consecutive: int, positions: dict) -> None:
    """扫描周期连续超时。"""
    if not _should_send("timeout", _COOLDOWN_WARNING):
        return
    symbols = list(positions.keys()) if positions else ["无持仓"]
    _post(
        f"【二级告警】{_ENV_TAG}\n"
        f"接口超时 | 连续 {consecutive} 次，请检查持仓\n"
        f"当前持仓（{len(symbols)} 个）：{', '.join(symbols)}"
    )


def send_no_signal_heartbeat(idle_hours: float, positions: dict) -> None:
    """心跳通知：超过指定小时未开新仓，每 4 小时最多发一次。"""
    if not _should_send("no_signal_heartbeat", 4 * 3600):
        return
    pos_count = len(positions)
    pos_desc  = f"{pos_count} 个：{', '.join(positions.keys())}" if positions else "0 个（空仓）"
    _post(
        f"【INFO】{_ENV_TAG}\n"
        f"服务运行正常，暂无符合条件信号\n"
        f"已 {idle_hours:.0f} 小时未开新仓\n"
        f"当前持仓 {pos_desc}"
    )
