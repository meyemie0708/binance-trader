import math
from client.binance_client import BinanceClient
from config import settings
from utils.logger import logger
from utils import trade_recorder
from utils.notifier import send_order_failed, send_sl_order_failed, send_position_opened, send_position_added
from utils.risk_profile import get_risk_profile


def _get_lot_limits(client: BinanceClient, symbol: str) -> tuple[float, float, int]:
    """
    返回 (market_max_qty, lot_step_size, precision)。
    市价单 / STOP_MARKET 均受 MARKET_LOT_SIZE.maxQty 约束。
    """
    info = client.get_symbol_info(symbol)
    max_qty   = float("inf")
    step_size = 0.001
    for f in info.get("filters", []):
        if f["filterType"] == "MARKET_LOT_SIZE":
            if f.get("maxQty"):
                max_qty = float(f["maxQty"])
            if f.get("stepSize"):
                step_size = float(f["stepSize"])
            break
        if f["filterType"] == "LOT_SIZE":        # fallback
            if f.get("maxQty"):
                max_qty = float(f["maxQty"])
            if f.get("stepSize"):
                step_size = float(f["stepSize"])
    precision = max(0, round(-math.log10(step_size))) if step_size > 0 else 0
    return max_qty, step_size, precision


def _place_market_orders_split(client: BinanceClient, symbol: str, side: str, quantity: float) -> None:
    """市价单下单，按 MARKET_LOT_SIZE.maxQty 自动拆单。"""
    max_qty, step_size, precision = _get_lot_limits(client, symbol)
    remaining = quantity
    batch = 1
    while remaining > 0:
        chunk = min(remaining, max_qty)
        chunk = math.floor(chunk / step_size) * step_size
        chunk = round(chunk, precision)
        if chunk <= 0:
            break
        logger.info(f"[{symbol}] 拆单平仓 批次={batch} {side} {chunk}（剩余={remaining:.4f}）")
        client.place_market_order(symbol, side, chunk)
        remaining = round(remaining - chunk, precision)
        batch += 1


def _place_stop_orders_split(client: BinanceClient, symbol: str, side: str,
                              stop_price: float, quantity: float) -> None:
    """
    止损单下单，按 MARKET_LOT_SIZE.maxQty 自动拆单。
    多个 STOP_MARKET reduceOnly 单同时存在时，触发后依次平仓，合计等于持仓量，安全可用。
    """
    max_qty, step_size, precision = _get_lot_limits(client, symbol)
    remaining = quantity
    batch = 1
    while remaining > 0:
        chunk = min(remaining, max_qty)
        chunk = math.floor(chunk / step_size) * step_size
        chunk = round(chunk, precision)
        if chunk <= 0:
            break
        logger.info(f"[{symbol}] 拆单止损 批次={batch} {side} stopPrice={stop_price:.6f} qty={chunk}")
        client.place_stop_order(symbol, side, stop_price, "STOP_MARKET", chunk)
        remaining = round(remaining - chunk, precision)
        batch += 1


def _build_cfg(symbol: str) -> dict:
    """构建单币种开仓配置（不再依赖 market_scanner）"""
    return {
        "symbol":           symbol,
        "leverage":         settings.LEVERAGE,
        "position_size_pct": settings.POSITION_SIZE_PCT,
        "sl_pct":           0.015,   # 兜底固定止损 1.5%（MA60 不可用时）
    }


def _resolve_entry_price(client: BinanceClient, symbol: str, resp: dict) -> float:
    """从市价单响应里取成交均价；缺失时退回标记价，避免 KeyError 中断保护挂单。"""
    for key in ("avgPrice", "price"):
        raw = resp.get(key)
        if raw is None:
            continue
        price = float(raw)
        if price > 0:
            return price
    logger.warning(f"[{symbol}] 市价单响应无成交均价，改用标记价估算止损")
    return client.get_mark_price(symbol)


def _emergency_close(client: BinanceClient, symbol: str, side: str, quantity: float, note: str) -> bool:
    close_side = "SELL" if side == "LONG" else "BUY"
    try:
        client.cancel_all_orders(symbol)
    except Exception as e:
        logger.warning(f"[{symbol}] 紧急平仓前撤单异常，继续尝试市价平仓: {e}")
    try:
        _place_market_orders_split(client, symbol, close_side, quantity)
    except Exception as e:
        logger.error(f"[{symbol}] 紧急市价平仓失败: {e}")
        send_order_failed(symbol, side, "close", f"emergency close failed: {e}")
        return False
    trade_recorder.record(symbol, "close", side, quantity, note=note)
    logger.info(f"[{symbol}] 紧急市价平仓完成 | {side}  数量={quantity}  reason={note}")
    return True


def _calc_quantity(client: BinanceClient, cfg: dict) -> float:
    symbol      = cfg["symbol"]
    balance     = client.get_usdt_balance()
    mark_price  = client.get_mark_price(symbol)
    usdt_to_use = balance * cfg["position_size_pct"] * cfg["leverage"]

    # 市价单精度/上限均受 MARKET_LOT_SIZE 约束（LOT_SIZE 只适用于限价单）
    _, step_size, precision = _get_lot_limits(client, symbol)

    quantity  = math.floor((usdt_to_use / mark_price) / step_size) * step_size
    quantity  = round(quantity, precision)

    min_notional = client.get_min_notional(symbol)
    # 本地检查加 10% 缓冲：mark price 与实际成交价存在微小差异，
    # 边界情况下计算值 ≥ min_notional 但下单时仍会被 -4164 拒绝
    if quantity * mark_price < min_notional * 1.1:
        logger.warning(
            f"[{symbol}] 名义价值 {quantity * mark_price:.2f}U "
            f"低于最小要求 {min_notional}U（含缓冲 {min_notional * 1.1:.2f}U），跳过开仓"
        )
        return 0.0

    margin_used = usdt_to_use / cfg["leverage"]
    logger.info(
        f"[{symbol}] 开仓计算 | 余额={balance:.2f}U  标记价={mark_price:.4f}  "
        f"保证金={margin_used:.2f}U  名义={usdt_to_use:.2f}U  数量={quantity}"
    )
    return quantity


def open_long(client: BinanceClient, symbol: str, is_breakout: bool = False) -> bool:
    cfg = _build_cfg(symbol)
    if is_breakout:
        cfg["position_size_pct"] = settings.BREAKOUT_POSITION_SIZE_PCT
    logger.info(f"[{symbol}] --- 开多 ---")
    client.set_leverage(symbol, cfg["leverage"])
    qty = _calc_quantity(client, cfg)
    if qty <= 0:
        return False

    # 开仓市价单也按 MARKET_LOT_SIZE.maxQty 拆单（与平仓/止损一致）
    try:
        _place_market_orders_split(client, symbol, "BUY", qty)
    except Exception as e:
        logger.error(f"[{symbol}] 开多市价单失败: {e}")
        send_order_failed(symbol, "LONG", "open", str(e))
        return False

    # 从持仓快照获取实际成交均价（拆单后 resp 无法聚合，直接查持仓）
    try:
        pos = client.get_position(symbol)
        entry_price = float(pos.get("entry_price") or 0)
        if entry_price <= 0:
            entry_price = client.get_mark_price(symbol)
        if entry_price <= 0:
            raise ValueError("无法获取有效入场价")
    except Exception as e:
        logger.error(f"[{symbol}] 无法确定开多入场价，市价平仓避免裸仓: {e}")
        send_sl_order_failed(symbol, "LONG", f"entry price unavailable: {e}")
        _emergency_close(client, symbol, "LONG", qty, "entry_price_failed")
        return False

    try:
        mark_price = client.get_mark_price(symbol)
        profile    = get_risk_profile(client, symbol, "LONG", entry_price, mark_price, is_breakout=is_breakout)
    except Exception as e:
        logger.warning(f"[{symbol}] 动态风控计算失败，回退固定止损: {e}")
        profile = {"mode": "FALLBACK", "sl_price": entry_price * (1 - cfg["sl_pct"])}
    sl_price = profile["sl_price"]

    # 开仓时止损不得低于成本价（保本保护）
    if sl_price < entry_price:
        logger.info(f"[{symbol}] 开多保本修正 | MA60止损={sl_price:.6f} < 入场={entry_price:.6f}，使用固定止损")
        sl_price = entry_price * (1 - cfg["sl_pct"])

    # 止损单：关键保护，失败必须平仓（超限时自动拆单）
    try:
        _place_stop_orders_split(client, symbol, "SELL", sl_price, qty)
    except Exception as e:
        logger.error(f"[{symbol}] 止损挂单失败，市价平仓避免裸仓: {e}")
        send_sl_order_failed(symbol, "LONG", str(e))
        _emergency_close(client, symbol, "LONG", qty, "sl_order_failed")
        return False

    mode = profile["mode"]
    logger.info(
        f"[{symbol}] 多单已建 | 入场={entry_price:.6f}  SL={sl_price:.6f}  模式={mode}"
    )
    send_position_opened(symbol, "LONG", entry_price, qty, sl_price, mode, f"MA60止损={sl_price:.6f}")
    trade_recorder.record(symbol, "open", "LONG", qty, entry_price, 0, sl_price, mode,
                          symbol_type="breakout" if is_breakout else "signal")
    return True


def open_short(client: BinanceClient, symbol: str, is_breakout: bool = False) -> bool:
    cfg = _build_cfg(symbol)
    if is_breakout:
        cfg["position_size_pct"] = settings.BREAKOUT_POSITION_SIZE_PCT
    logger.info(f"[{symbol}] --- 开空 ---")
    client.set_leverage(symbol, cfg["leverage"])
    qty = _calc_quantity(client, cfg)
    if qty <= 0:
        return False

    # 开仓市价单也按 MARKET_LOT_SIZE.maxQty 拆单
    try:
        _place_market_orders_split(client, symbol, "SELL", qty)
    except Exception as e:
        logger.error(f"[{symbol}] 开空市价单失败: {e}")
        send_order_failed(symbol, "SHORT", "open", str(e))
        return False

    # 从持仓快照获取实际成交均价
    try:
        pos = client.get_position(symbol)
        entry_price = float(pos.get("entry_price") or 0)
        if entry_price <= 0:
            entry_price = client.get_mark_price(symbol)
        if entry_price <= 0:
            raise ValueError("无法获取有效入场价")
    except Exception as e:
        logger.error(f"[{symbol}] 无法确定开空入场价，市价平仓避免裸仓: {e}")
        send_sl_order_failed(symbol, "SHORT", f"entry price unavailable: {e}")
        _emergency_close(client, symbol, "SHORT", qty, "entry_price_failed")
        return False

    try:
        mark_price = client.get_mark_price(symbol)
        profile    = get_risk_profile(client, symbol, "SHORT", entry_price, mark_price, is_breakout=is_breakout)
    except Exception as e:
        logger.warning(f"[{symbol}] 动态风控计算失败，回退固定止损: {e}")
        profile = {"mode": "FALLBACK", "sl_price": entry_price * (1 + cfg["sl_pct"])}
    sl_price = profile["sl_price"]

    # 开仓时止损不得高于成本价（保本保护）
    if sl_price > entry_price:
        logger.info(f"[{symbol}] 开空保本修正 | MA60止损={sl_price:.6f} > 入场={entry_price:.6f}，使用固定止损")
        sl_price = entry_price * (1 + cfg["sl_pct"])

    # 止损单：关键保护，失败必须平仓（超限时自动拆单）
    try:
        _place_stop_orders_split(client, symbol, "BUY", sl_price, qty)
    except Exception as e:
        logger.error(f"[{symbol}] 止损挂单失败，市价平仓避免裸仓: {e}")
        send_sl_order_failed(symbol, "SHORT", str(e))
        _emergency_close(client, symbol, "SHORT", qty, "sl_order_failed")
        return False

    mode = profile["mode"]
    logger.info(
        f"[{symbol}] 空单已建 | 入场={entry_price:.6f}  SL={sl_price:.6f}  模式={mode}"
    )
    send_position_opened(symbol, "SHORT", entry_price, qty, sl_price, mode, f"MA60止损={sl_price:.6f}")
    trade_recorder.record(symbol, "open", "SHORT", qty, entry_price, 0, sl_price, mode,
                          symbol_type="breakout" if is_breakout else "signal")
    return True


def add_to_position(client: BinanceClient, symbol: str, side: str) -> bool:
    """盈利后加仓：追加半仓，撤旧止损/止盈，按新均价重新挂止损单。"""
    cfg = _build_cfg(symbol)
    cfg["position_size_pct"] = settings.ADD_POSITION_SIZE_PCT

    qty = _calc_quantity(client, cfg)
    if qty <= 0:
        return False

    order_side = "BUY" if side == "LONG" else "SELL"
    try:
        client.place_market_order(symbol, order_side, qty)
    except Exception as e:
        logger.error(f"[{symbol}] 加仓市价单失败: {e}")
        send_order_failed(symbol, side, "add", str(e))
        return False

    new_pos   = client.get_position(symbol)
    new_entry = new_pos["entry_price"]
    new_qty   = new_pos["quantity"]
    if not new_entry or not new_qty:
        logger.error(f"[{symbol}] 加仓后无法获取新持仓信息，紧急平仓")
        _emergency_close(client, symbol, side, qty, "add_pos_info_failed")
        return False

    mark = client.get_mark_price(symbol)
    client.cancel_all_orders(symbol)

    try:
        profile = get_risk_profile(client, symbol, side, new_entry, mark)
    except Exception as e:
        logger.warning(f"[{symbol}] 加仓后风控计算失败，回退固定止损: {e}")
        sl_pct   = cfg["sl_pct"]
        sl_price = new_entry * (1 - sl_pct) if side == "LONG" else new_entry * (1 + sl_pct)
        profile  = {"mode": "FALLBACK", "sl_price": sl_price}

    sl_price = profile["sl_price"]

    # 滚仓保本：止损不得劣于新均价（成本价）
    if side == "LONG" and sl_price < new_entry:
        logger.info(
            f"[{symbol}] 滚仓保本修正 | MA60止损={sl_price:.6f} < 新均价={new_entry:.6f}，"
            f"止损上移至成本价"
        )
        sl_price = new_entry
    elif side == "SHORT" and sl_price > new_entry:
        logger.info(
            f"[{symbol}] 滚仓保本修正 | MA60止损={sl_price:.6f} > 新均价={new_entry:.6f}，"
            f"止损下移至成本价"
        )
        sl_price = new_entry

    sl_side = "SELL" if side == "LONG" else "BUY"
    try:
        _place_stop_orders_split(client, symbol, sl_side, sl_price, new_qty)
    except Exception as e:
        logger.error(f"[{symbol}] 加仓后止损挂单失败，紧急平仓: {e}")
        _emergency_close(client, symbol, side, new_qty, "add_sl_failed")
        return False

    mode = profile["mode"]
    logger.info(
        f"[{symbol}] 加仓完成 | 方向={side} 新均价={new_entry:.6f} 新数量={new_qty} "
        f"SL={sl_price:.6f} 模式={mode}"
    )
    send_position_added(symbol, side, new_entry, new_qty, sl_price, mode, f"MA60止损={sl_price:.6f}")
    trade_recorder.record(symbol, "add", side, qty, new_entry, 0, sl_price, mode)
    return True


def close_position(client: BinanceClient, symbol: str, side: str, quantity: float) -> bool:
    if quantity <= 0:
        return False
    client.cancel_all_orders(symbol)
    close_side = "SELL" if side == "LONG" else "BUY"
    try:
        _place_market_orders_split(client, symbol, close_side, quantity)
    except Exception as e:
        logger.error(f"[{symbol}] 平仓市价单失败: {e}")
        send_order_failed(symbol, side, "close", str(e))
        return False
    trade_recorder.record(symbol, "close", side, quantity, note="signal_reverse")
    logger.info(f"[{symbol}] 持仓已平 | {side}  数量={quantity}")
    return True
