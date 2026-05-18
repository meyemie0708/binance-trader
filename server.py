"""
启动方式：.venv/bin/python server.py
同时运行交易主循环（后台线程）+ FastAPI HTTP 服务（主线程，端口 8888）
"""
import time
import threading
from datetime import datetime

import uvicorn

from client.binance_client import BinanceClient
from main import _run_cycle
from config import settings
from utils.logger import logger
from api.state import trader_state


def _check_closed_positions(client: BinanceClient, prev: dict, curr: dict, reversed_symbols: set) -> None:
    """
    检测本轮消失的持仓，区分平仓类型并逐一发飞书 INFO 通知：
      - 信号反转  reversed_symbols 中的品种
      - 追踪止盈  外部平仓且 PnL > 0
      - 止损      外部平仓且 PnL <= 0
    """
    from utils.notifier import send_position_closed

    for symbol, pos in prev.items():
        # 反转品种：旧仓已关闭，新仓已开（symbol 仍在 curr 但方向变了），需要先检查
        is_reversal = symbol in reversed_symbols
        if symbol in curr and not is_reversal:
            continue

        entry = pos.get("entry_price", 0)
        side  = pos.get("side", "")
        if not entry:
            continue

        try:
            # 仅查询当前仓位开仓时间之后的交易，防止同品种历史旧平仓记录污染
            open_time_ms = pos.get("open_time_ms", 0)
            trade_kwargs: dict = {"symbol": symbol, "limit": 50}
            if open_time_ms > 0:
                trade_kwargs["startTime"] = open_time_ms
            trades = client._client.futures_account_trades(**trade_kwargs)

            close_side   = "SELL" if side == "LONG" else "BUY"
            # 只保留平仓交易（realizedPnl != 0），排除同方向开新仓的交易（realizedPnl = 0）
            close_trades = [
                t for t in trades
                if t.get("side") == close_side and float(t.get("realizedPnl", 0)) != 0
            ]
            if not close_trades:
                continue
            total_qty   = sum(float(t.get("qty", 0)) for t in close_trades)
            close_price = (
                sum(float(t["price"]) * float(t["qty"]) for t in close_trades) / total_qty
                if total_qty > 0 else 0.0
            )
            total_pnl   = sum(float(t.get("realizedPnl", 0)) for t in close_trades)
        except Exception as e:
            logger.warning(f"[{symbol}] 无法获取平仓详情: {e}")
            continue

        if is_reversal:
            close_type = "信号反转"
        elif total_pnl >= 0:
            close_type = "追踪止盈"
        else:
            close_type = "止损"

        logger.info(f"[{symbol}] {close_type} | 入场={entry:.6f} 平仓={close_price:.6f} PnL={total_pnl:+.4f}U")
        send_position_closed(symbol, side, entry, close_price, total_pnl, close_type)


_recent_reversals: set[str] = set()
_recent_reversals_lock = threading.Lock()


def _sl_guard_loop(client: BinanceClient) -> None:
    """每 SL_GUARD_INTERVAL_SEC 秒检查一次所有持仓的止损保护。
    独立于信号扫描主循环，确保行情突变时能及时收紧止损，防止爆仓。"""
    from monitor.sl_guard import ensure_sl_orders
    from scanner.market_scanner import get_all_positions
    from utils.trade_lock import TRADE_LOCK

    logger.info(f"[sl_guard] 止损守护线程已启动（间隔 {settings.SL_GUARD_INTERVAL_SEC}s）")
    while True:
        time.sleep(settings.SL_GUARD_INTERVAL_SEC)
        try:
            with TRADE_LOCK:
                positions = get_all_positions(client)
                if positions:
                    ensure_sl_orders(client, positions)
        except Exception as e:
            logger.warning(f"[sl_guard] 止损守护异常: {e}")


def _position_watch_loop(client: BinanceClient) -> None:
    """每 60s 快速检测持仓变化，TP/SL 触发后立即发送通知，不等主扫描周期。"""
    from scanner.market_scanner import get_all_positions
    try:
        prev: dict = get_all_positions(client)
        logger.info(f"[position_watch] 初始持仓快照: {list(prev.keys()) or '无'}")
    except Exception as e:
        logger.warning(f"[position_watch] 初始持仓加载失败，从空快照开始: {e}")
        prev = {}
    while True:
        time.sleep(60)
        try:
            curr = get_all_positions(client)
            with _recent_reversals_lock:
                reversals = set(_recent_reversals)
                _recent_reversals.clear()
            _check_closed_positions(client, prev, curr, reversals)
            prev = dict(curr)
        except Exception as e:
            logger.warning(f"[position_watch] 检查异常: {e}")


def _startup_position_check(client: BinanceClient) -> dict:
    """
    启动前置检查：扫描所有持仓的当前信号，平掉与持仓方向明确反向的仓位。
    返回检查完毕后的最新持仓快照（供主循环 prev_positions 初始化使用）。

    平仓条件（严格）：信号明确反向才平，HOLD 信号不动（可能只是无信号，不代表反转）。
    """
    from scanner.market_scanner import get_all_positions, scan_signals
    from strategy.bb_ma_strategy import SIGNAL_LONG, SIGNAL_SHORT
    from order.order_manager import close_position
    from utils.notifier import send_position_closed
    from utils.trade_lock import TRADE_LOCK

    logger.info("[startup_check] ══ 启动前置检查开始 ══")

    positions = get_all_positions(client)
    if not positions:
        logger.info("[startup_check] 无持仓，跳过信号核查")
        return positions

    logger.info(f"[startup_check] 持仓 {len(positions)} 个，扫描信号中...")
    signals = scan_signals(client, list(positions.keys()), max_workers=4)

    closed: list[str] = []
    for symbol, pos in list(positions.items()):
        side = pos["side"]
        sig  = signals.get(symbol)
        conflict = (side == "LONG" and sig == SIGNAL_SHORT) or \
                   (side == "SHORT" and sig == SIGNAL_LONG)

        if not conflict:
            logger.info(f"[startup_check] [{symbol}] {side} 信号={sig} → 保留")
            continue

        # 信号明确反向，平仓
        logger.warning(f"[startup_check] [{symbol}] {side} 信号={sig} → 反转，平仓")
        with TRADE_LOCK:
            mark = client.get_mark_price(symbol)
            entry = pos["entry_price"]
            if close_position(client, symbol, side, pos["quantity"]):
                pnl_est = (mark - entry) * pos["quantity"] if side == "LONG" \
                          else (entry - mark) * pos["quantity"]
                send_position_closed(symbol, side, entry, mark, pnl_est, "启动检查反转平仓")
                positions.pop(symbol, None)
                closed.append(symbol)
            else:
                logger.error(f"[startup_check] [{symbol}] 平仓失败，保留持仓")

    if closed:
        logger.warning(f"[startup_check] 已平仓 {len(closed)} 个反转品种: {closed}")
    else:
        logger.info("[startup_check] 所有持仓信号正常，无需平仓")

    logger.info("[startup_check] ══ 启动前置检查完成 ══")
    return get_all_positions(client)


def _trading_loop():
    if not settings.API_KEY or not settings.API_SECRET:
        logger.error("BINANCE_API_KEY / BINANCE_API_SECRET 未配置")
        return

    client = BinanceClient()
    from api.deps import set_client
    set_client(client)

    if client.is_hedge_mode():
        logger.error("检测到双向持仓模式，请关闭后重启")
        return

    trader_state.running = True
    trader_state.started_at = datetime.now()
    logger.info("交易主循环已启动（后台线程）")

    threading.Thread(
        target=_position_watch_loop, args=(client,), daemon=True, name="PositionWatch"
    ).start()
    threading.Thread(
        target=_sl_guard_loop, args=(client,), daemon=True, name="SlGuard"
    ).start()

    from monitor.ip_guard import check_ip_change
    from monitor.daily_report import check_daily_report
    from scanner.market_scanner import get_all_positions
    consecutive_timeout = 0
    cached_positions: dict = {}

    # ── 启动前置检查：核查持仓信号，平掉服务停机期间已反转的仓位 ──
    try:
        prev_positions = _startup_position_check(client)
    except Exception as e:
        logger.warning(f"[startup_check] 启动检查异常，跳过: {e}")
        try:
            prev_positions = get_all_positions(client)
        except Exception:
            prev_positions = {}

    while True:
        try:
            check_ip_change()
            check_daily_report(client)
            curr_positions, reversed_symbols = _run_cycle(client)
            _check_closed_positions(client, prev_positions, curr_positions, reversed_symbols)
            if reversed_symbols:
                with _recent_reversals_lock:
                    _recent_reversals.update(reversed_symbols)
            prev_positions  = dict(curr_positions)
            cached_positions = curr_positions
            trader_state.last_scan_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            trader_state.scan_count += 1
            consecutive_timeout = 0
        except Exception as e:
            consecutive_timeout += 1
            logger.exception(f"扫描周期异常: {e}")
            if consecutive_timeout >= settings.TIMEOUT_ALERT_THRESHOLD:
                from utils.notifier import send_timeout_alert
                send_timeout_alert(consecutive_timeout, cached_positions)
        time.sleep(settings.SCAN_INTERVAL_SEC)


def main():
    logger.info("系统启动（API + 主循环模式）")

    if not settings.API_KEY or not settings.API_SECRET:
        logger.error("BINANCE_API_KEY / BINANCE_API_SECRET 未配置")
        return

    if settings.API_HOST not in ("127.0.0.1", "localhost", "::1") and not settings.API_TOKEN:
        logger.error("API_HOST 非本机监听时必须配置 API_TOKEN，已拒绝启动以避免未授权平仓/撤单")
        return

    t = threading.Thread(target=_trading_loop, daemon=True, name="TradingLoop")
    t.start()

    uvicorn.run(
        "api.app:app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
