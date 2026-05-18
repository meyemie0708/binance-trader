import json
import pathlib
import time
from client.binance_client import BinanceClient
from scanner.market_scanner import get_qualified_symbols, get_breakout_symbols, scan_signals, get_all_positions
from strategy.bb_ma_strategy import SIGNAL_LONG, SIGNAL_SHORT
from order.order_manager import open_long, open_short, close_position, add_to_position
from monitor.sl_guard import ensure_sl_orders
from config import settings
from utils.logger import logger
from utils.trade_lock import TRADE_LOCK


_ADD_STATE_FILE = pathlib.Path("data/add_counts.json")

def _load_add_counts() -> dict[str, int]:
    """从文件恢复加仓次数，避免重启后重复加仓。"""
    try:
        if _ADD_STATE_FILE.exists():
            return json.loads(_ADD_STATE_FILE.read_text())
    except Exception as e:
        logger.warning(f"加仓状态文件读取失败，从空状态启动: {e}")
    return {}

def _save_add_counts() -> None:
    try:
        _ADD_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _ADD_STATE_FILE.write_text(json.dumps(_add_counts))
    except Exception as e:
        logger.warning(f"加仓状态保存失败: {e}")


_add_counts: dict[str, int] = _load_add_counts()   # {symbol: 已加仓次数}，持久化到文件
_open_timestamps: dict[str, float] = {}             # {symbol: 上次开仓时间戳}，防止止损后立即重进
_MIN_REOPEN_SEC = 8 * 3600                          # 止损后同品种最少冷却 8 小时
_last_open_time: float = time.time()                # 最后一次开新仓的时间戳（初始为启动时刻）
_NO_SIGNAL_ALERT_HOURS = 4                          # 超过此小时数未开仓则发心跳通知


def _mark_opened() -> None:
    """记录最新开仓时间（重置心跳计时器）。"""
    global _last_open_time
    _last_open_time = time.time()


def _run_cycle(client: BinanceClient) -> tuple[dict, set[str]]:
    with TRADE_LOCK:
        return _run_cycle_locked(client)


def _run_cycle_locked(client: BinanceClient) -> tuple[dict, set[str]]:
    logger.info("=" * 50)
    logger.info("开始扫描周期")

    # 1. 拉取符合量能要求的品种（按成交量降序）+ 突破量能品种
    qualified, tickers = get_qualified_symbols(client)
    if not qualified:
        logger.warning("未找到符合量能条件的品种，跳过本轮")
        return get_all_positions(client), set()
    breakout_list = get_breakout_symbols(client, tickers)
    breakout: dict[str, str] = {b["symbol"]: b["direction"] for b in breakout_list}

    from api.state import trader_state
    trader_state.breakout_symbols = breakout_list

    # 2. 当前所有持仓
    positions = get_all_positions(client)
    logger.info(f"当前持仓数: {len(positions)}  品种: {list(positions.keys())}")

    # 3. 扫描目标 = 前150大量能品种 ∪ 突破品种 ∪ 持仓品种（持仓和突破始终保留）
    # 限制 qualified 数量：500+ 品种全量扫描会触发大量超时，前150已覆盖市场主要流动性
    qualified_scan = qualified[:150]
    scan_targets = list(dict.fromkeys(qualified_scan + list(breakout.keys()) + list(positions.keys())))
    signals = scan_signals(client, scan_targets)

    # 4. 先处理持仓品种（平仓 / 反转），记录本轮发生反转的品种
    reversed_symbols: set[str] = set()
    for symbol, pos in list(positions.items()):
        sig = signals.get(symbol)
        if sig is None:
            continue
        current_side = pos["side"]

        if current_side == "LONG" and sig == SIGNAL_SHORT:
            logger.info(f"[{symbol}] 信号反转 SHORT，平多仓")
            if close_position(client, symbol, "LONG", pos["quantity"]):
                positions.pop(symbol, None)
                reversed_symbols.add(symbol)
            else:
                logger.error(f"[{symbol}] 平多失败，保留持仓快照并跳过反手开仓")

        elif current_side == "SHORT" and sig == SIGNAL_LONG:
            logger.info(f"[{symbol}] 信号反转 LONG，平空仓")
            if close_position(client, symbol, "SHORT", pos["quantity"]):
                positions.pop(symbol, None)
                reversed_symbols.add(symbol)
            else:
                logger.error(f"[{symbol}] 平空失败，保留持仓快照并跳过反手开仓")

    # 4.5 加仓检查：持仓浮盈 >= ADD_PROFIT_PCT 且未达加仓上限
    for symbol, pos in list(positions.items()):
        side           = pos["side"]
        entry_price    = pos.get("entry_price", 0)
        quantity       = pos.get("quantity", 0)
        unrealized_pnl = pos.get("unrealized_pnl", 0)

        if quantity <= 0 or entry_price <= 0:
            continue
        if _add_counts.get(symbol, 0) >= settings.MAX_ADD_COUNT:
            continue
        if unrealized_pnl <= 0:
            continue

        profit_pct = unrealized_pnl / (entry_price * quantity)
        if profit_pct < settings.ADD_PROFIT_PCT:
            continue

        logger.info(
            f"[{symbol}] 触发加仓 | 浮盈={profit_pct:.2%}  "
            f"已加仓次数={_add_counts.get(symbol, 0)}"
        )
        if add_to_position(client, symbol, side):
            _add_counts[symbol] = _add_counts.get(symbol, 0) + 1
            _save_add_counts()

    # 5. 开新仓（按量能优先，不超过 MAX_POSITIONS）
    # step4 已同步平仓结果到 positions，用内存计数即可（末尾 final_positions 做最终校验）
    # 优先遍历常规品种，再追加突破专属品种（未在 qualified 里的）
    qualified_set = set(qualified)
    open_candidates = qualified + [s for s in breakout if s not in qualified_set]
    live_count = len(positions)
    for symbol in open_candidates:
        # 白名单品种（本轮刚反转的）允许在超限时仍开反向仓
        is_whitelist_reversal = (
            symbol in settings.POSITION_LIMIT_WHITELIST
            and symbol in reversed_symbols
        )
        if live_count >= settings.MAX_POSITIONS and not is_whitelist_reversal:
            logger.info(f"已达最大持仓数 {settings.MAX_POSITIONS}，停止新开仓")
            break

        if symbol in positions:
            continue

        # 止损冷却：同品种上次开仓不足 4 小时，跳过
        last_open = _open_timestamps.get(symbol, 0)
        elapsed = time.time() - last_open
        if elapsed < _MIN_REOPEN_SEC:
            remaining = int((_MIN_REOPEN_SEC - elapsed) / 60)
            logger.info(f"[{symbol}] 冷却中，距上次开仓 {int(elapsed/60)}分钟，还需等待 {remaining}分钟")
            continue

        sig = signals.get(symbol)
        is_breakout = symbol in breakout
        if sig == SIGNAL_LONG:
            logger.info(f"[{symbol}] 信号 LONG，开多仓{'（突破品种）' if is_breakout else ''}")
            if open_long(client, symbol, is_breakout=is_breakout):
                positions[symbol] = {"side": "LONG"}
                _open_timestamps[symbol] = time.time()
                live_count += 1
                _mark_opened()

        elif sig == SIGNAL_SHORT:
            logger.info(f"[{symbol}] 信号 SHORT，开空仓{'（突破品种）' if is_breakout else ''}")
            if open_short(client, symbol, is_breakout=is_breakout):
                positions[symbol] = {"side": "SHORT"}
                _open_timestamps[symbol] = time.time()
                live_count += 1
                _mark_opened()

    final_positions = get_all_positions(client)
    # 清理已平仓品种的加仓计数
    cleaned = set(_add_counts) - set(final_positions)
    for closed_sym in cleaned:
        _add_counts.pop(closed_sym, None)
    if cleaned:
        _save_add_counts()
    logger.info(f"本轮扫描完成，持仓数: {len(final_positions)}")
    return final_positions, reversed_symbols


def main():
    logger.info("交易系统启动（全市场扫描模式）")

    if not settings.API_KEY or not settings.API_SECRET:
        logger.error("BINANCE_API_KEY / BINANCE_API_SECRET 未配置，请检查 .env 文件")
        return

    client = BinanceClient()

    if client.is_hedge_mode():
        logger.error("检测到双向持仓模式（Hedge Mode），本系统仅支持单向持仓，请关闭后重启")
        return

    logger.info(f"扫描间隔: {settings.SCAN_INTERVAL_SEC}s  最大持仓数: {settings.MAX_POSITIONS}  量能门槛: {settings.MIN_24H_VOLUME_USDT/1e8:.0f}亿U")

    while True:
        try:
            final_positions, _ = _run_cycle(client)
        except Exception as e:
            logger.exception(f"扫描周期异常: {e}")
            final_positions = {}

        # 心跳检查：超过 N 小时未开新仓则发通知（证明服务在跑但无信号）
        idle_hours = (time.time() - _last_open_time) / 3600
        if idle_hours >= _NO_SIGNAL_ALERT_HOURS:
            from utils.notifier import send_no_signal_heartbeat
            send_no_signal_heartbeat(idle_hours, final_positions)

        logger.info(f"等待 {settings.SCAN_INTERVAL_SEC}s 后进入下一轮")
        time.sleep(settings.SCAN_INTERVAL_SEC)


if __name__ == "__main__":
    main()
