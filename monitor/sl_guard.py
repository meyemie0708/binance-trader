"""
动态止损守护模块（基于布林带 + MA60 + 多周期缩减）

核心逻辑：
  ① MA60 追踪止损（只收紧不放宽）— 生命线，跌破立即平仓
  ② 乌云盖顶 → 提前收紧止损至当前价 1% 内
  ③ 出场决策（按 BB 位置缩减周期判断）：
       HOLDING : 不挂止盈，握紧筹码
       MIDDLE  : 缩1周期(→1h)，1h向下则割肉，1h向上则继续持有
       UPPER   : 缩2周期(→30m+15m)，30m向下+15m确认则出货
"""

from binance.exceptions import BinanceAPIException

from client.binance_client import BinanceClient
from config import settings
from utils import trade_recorder
from utils.logger import logger
from utils.risk_profile import MODE_HOLDING, MODE_MIDDLE, MODE_UPPER, get_risk_profile
from strategy.bb_ma_strategy import (
    _ma_convergence_direction,
    _detect_macd_divergence,
)

_STOP_TYPES = {"STOP_MARKET", "STOP"}
_TP_TYPES   = {"TAKE_PROFIT_MARKET", "TRAILING_STOP_MARKET"}


# ═════════════════════════════════════════════════════════
# 工具函数
# ═════════════════════════════════════════════════════════

def _order_type(order: dict) -> str:
    return order.get("type") or order.get("orderType") or ""


def _order_id(order: dict) -> int | None:
    raw = order.get("algoId") if "algoId" in order else order.get("orderId")
    return int(raw) if raw is not None else None


def _is_algo(order: dict) -> bool:
    return "algoId" in order


def _trigger_price(order: dict) -> float:
    if _order_type(order) == "TRAILING_STOP_MARKET":
        return float(order.get("activatePrice") or order.get("activationPrice") or 0)
    return float(order.get("triggerPrice") or order.get("stopPrice") or 0)


def _order_side(order: dict) -> str:
    return order.get("side") or order.get("orderSide") or ""


def _find_first(orders: list[dict], types: set[str]) -> dict | None:
    for order in orders:
        if _order_type(order) in types:
            return order
    return None


def _cancel_order(client: BinanceClient, symbol: str, order: dict, reason: str) -> bool:
    order_id = _order_id(order)
    if order_id is None:
        logger.warning(f"[{symbol}] 无法撤销挂单，缺少 orderId/algoId | {reason}")
        return False
    try:
        client.cancel_order(symbol, order_id, _is_algo(order))
        logger.info(f"[{symbol}] 已撤销 {_order_type(order)} | reason={reason}")
        return True
    except Exception as e:
        logger.error(f"[{symbol}] 撤销 {_order_type(order)} 失败 | reason={reason}: {e}")
        return False


def _cancel_orders(client: BinanceClient, symbol: str, orders: list[dict], types: set[str], reason: str) -> None:
    for order in orders:
        if _order_type(order) in types:
            _cancel_order(client, symbol, order, reason)


def _stop_crossed(side: str, stop_price: float, mark: float) -> bool:
    return (side == "LONG" and stop_price >= mark) or (side == "SHORT" and stop_price <= mark)


def _should_tighten_stop(side: str, current_stop: float, desired_stop: float) -> bool:
    """判断是否需要更新止损（只收紧不放宽，且变化超过最小阈值）"""
    threshold = settings.STOP_UPDATE_MIN_PCT
    if current_stop <= 0:
        return True
    if side == "LONG":
        return desired_stop > current_stop * (1 + threshold)
    return desired_stop < current_stop * (1 - threshold)


def _market_close(client: BinanceClient, symbol: str, side: str, qty: float, note: str) -> bool:
    from order.order_manager import _place_market_orders_split
    close_side = "SELL" if side == "LONG" else "BUY"
    try:
        client.cancel_all_orders(symbol)
        _place_market_orders_split(client, symbol, close_side, qty)
        trade_recorder.record(symbol, "close", side, qty, note=note)
        logger.info(f"[{symbol}] 市价平仓完成 | {side} qty={qty} reason={note}")
        return True
    except Exception as e:
        logger.error(f"[{symbol}] 市价平仓失败 | {side} qty={qty} reason={note}: {e}")
        return False


# ═════════════════════════════════════════════════════════
# 核心：MA60 追踪止损（只收紧不放宽）
# ═════════════════════════════════════════════════════════

def _ensure_stop(client: BinanceClient, symbol: str, side: str, qty: float,
                 orders: list[dict], stop_price: float, mark: float, mode: str) -> bool:
    """
    确保止损单存在且价格不低于 stop_price（只收紧）。
    止损价被市价穿越时立即市价平仓。
    返回 True=仓位保留，False=已平仓。
    """
    from utils.notifier import send_deep_loss_closed, send_no_sl_alert, send_sl_recovered

    close_side = "SELL" if side == "LONG" else "BUY"
    stale_side = "BUY"  if side == "LONG" else "SELL"

    # 撤销反方向的残留止损（上一个仓位遗留）
    for o in orders:
        if _order_type(o) in _STOP_TYPES and _order_side(o) == stale_side:
            logger.warning(
                f"[{symbol}] 发现反方向残留止损，撤销 | "
                f"{_order_side(o)} stopPrice={_trigger_price(o):.6f}"
            )
            _cancel_order(client, symbol, o, "stale stop from reversed position")

    # 当前方向止损单（拆单后可能有多个，全部收集）
    stop_orders = [
        o for o in orders if _order_type(o) in _STOP_TYPES and _order_side(o) == close_side
    ]

    # 止损价已被市价穿越 → 二次确认后平仓
    # 周末低流动性时 mark 价可能瞬间跳涨再回落，需重新拉取确认真实穿越
    if _stop_crossed(side, stop_price, mark):
        try:
            fresh_mark = client.get_mark_price(symbol)
        except Exception:
            fresh_mark = mark  # 拉取失败则沿用旧值，偏保守
        if not _stop_crossed(side, stop_price, fresh_mark):
            logger.warning(
                f"[{symbol}] [{mode}] 止损价疑似瞬间跳价，二次确认未穿越，跳过强制平仓 | "
                f"stop={stop_price:.6f} mark_old={mark:.6f} mark_new={fresh_mark:.6f}"
            )
            return True  # 仍视为仓位保留，等下一轮确认
        logger.error(
            f"[{symbol}] [{mode}] 止损价已被穿越（二次确认），立即平仓 | "
            f"side={side} stop={stop_price:.6f} mark={fresh_mark:.6f}"
        )
        if _market_close(client, symbol, side, qty, "ma60_stop_crossed"):
            send_deep_loss_closed(symbol, side)
        else:
            send_no_sl_alert(symbol, side)
        return False

    is_tighten = bool(stop_orders)
    if is_tighten:
        # 取所有止损单中最保守的那个作为比较基准
        # LONG：止损越高越紧（取最高）；SHORT：止损越低越紧（取最低）
        if side == "LONG":
            best_stop = max(_trigger_price(o) for o in stop_orders)
        else:
            best_stop = min(_trigger_price(o) for o in stop_orders)
        if not _should_tighten_stop(side, best_stop, stop_price):
            return True     # 当前止损已满足要求，无需更新
        # 撤销全部旧止损单（防止拆单产生的多个残留单）
        for o in stop_orders:
            _cancel_order(client, symbol, o, f"{mode} MA60 stop tighten")

    try:
        from order.order_manager import _place_stop_orders_split
        _place_stop_orders_split(client, symbol, close_side, stop_price, qty)
        logger.info(f"[{symbol}] [{mode}] MA60 止损已设置 | stopPrice={stop_price:.6f}")
        if not is_tighten:
            send_sl_recovered(symbol, side, stop_price)
        return True
    except BinanceAPIException as e:
        if e.code == -2021:
            logger.error(f"[{symbol}] 止损价穿越市价，立即平仓 | stop={stop_price:.6f} mark={mark:.6f}")
            if _market_close(client, symbol, side, qty, "ma60_stop_crossed"):
                send_deep_loss_closed(symbol, side)
            else:
                send_no_sl_alert(symbol, side)
        else:
            logger.error(f"[{symbol}] 止损设置失败，仓位保留: {e}")
            send_no_sl_alert(symbol, side)
    except Exception as e:
        logger.error(f"[{symbol}] 止损设置失败，仓位保留: {e}")
        send_no_sl_alert(symbol, side)
    return False


# ═════════════════════════════════════════════════════════
# BB 位置出场决策
# ═════════════════════════════════════════════════════════

def _handle_middle(client: BinanceClient, symbol: str, side: str, qty: float,
                   orders: list[dict], mark: float, profile: dict) -> None:
    """
    踩到 4h 中轨处理（心法第5、6、7条）
    缩1周期：4h → 1h，再用 15m 双重确认
      1h 反向 + 15m 确认反向 → 割肉出场
      1h 反向 但 15m 未确认 → 等待（可能是短期震荡）
      1h 同向 → 继续持有，等待反弹至上轨出货
      1h 混乱 → 保持观察，依赖 MA60 止损兜底
    """
    from utils.notifier import send_position_closed

    try:
        df_1h  = client.get_klines(symbol, "1h", settings.H1_KLINE_LIMIT)
        ma_dir_1h = _ma_convergence_direction(df_1h)
    except Exception as e:
        logger.warning(f"[{symbol}] 踩中轨获取 1h K 线失败: {e}")
        return

    # 15m 双重确认（心法第7条：中轨缩2周期）
    ma_dir_15m = "MIXED"
    try:
        df_15m    = client.get_klines(symbol, "15m", settings.M15_KLINE_LIMIT)
        ma_dir_15m = _ma_convergence_direction(df_15m)
    except Exception:
        pass

    entry = profile.get("entry_price", 0)

    if side == "LONG" and ma_dir_1h == "DOWN":
        # 15m 也反向（DOWN/CONVERGING）→ 确认割肉；15m 仍向上 → 等待
        if ma_dir_15m in ("DOWN", "CONVERGING"):
            logger.info(f"[{symbol}] 踩中轨 + 1h↓ + 15m({ma_dir_15m})确认 → 割肉出场")
            _cancel_orders(client, symbol, orders, _TP_TYPES, "middle: 1h+15m down exit")
            if _market_close(client, symbol, side, qty, "middle_1h_down"):
                pnl_est = (mark - entry) * qty if entry > 0 else 0
                send_position_closed(symbol, side, entry, mark, pnl_est, "踩中轨割肉")
        else:
            logger.info(f"[{symbol}] 踩中轨 + 1h↓ 但 15m({ma_dir_15m})未确认 → 等待")

    elif side == "SHORT" and ma_dir_1h == "UP":
        if ma_dir_15m in ("UP", "CONVERGING"):
            logger.info(f"[{symbol}] 踩中轨(空) + 1h↑ + 15m({ma_dir_15m})确认 → 割肉出场")
            _cancel_orders(client, symbol, orders, _TP_TYPES, "middle: 1h+15m up exit short")
            if _market_close(client, symbol, side, qty, "middle_1h_up"):
                pnl_est = (entry - mark) * qty if entry > 0 else 0
                send_position_closed(symbol, side, entry, mark, pnl_est, "踩中轨割肉(空)")
        else:
            logger.info(f"[{symbol}] 踩中轨(空) + 1h↑ 但 15m({ma_dir_15m})未确认 → 等待")

    elif side == "LONG" and ma_dir_1h == "UP":
        logger.info(f"[{symbol}] 踩中轨 + 1h仍向上 → 持有，等上轨出货")

    elif side == "SHORT" and ma_dir_1h == "DOWN":
        logger.info(f"[{symbol}] 踩中轨(空) + 1h仍向下 → 持有，等下轨出货")

    else:
        logger.info(f"[{symbol}] 踩中轨 + 1h方向混乱({ma_dir_1h}) → 保持观察")


def _handle_upper(client: BinanceClient, symbol: str, side: str, qty: float,
                  orders: list[dict], mark: float, profile: dict) -> None:
    """
    到达 4h 上轨（多头）/ 下轨（空头）处理（心法第3、5、7条）
    缩2周期：4h → 30m → 15m → 5m（最终微观触发）

    出货触发条件（满足其中之一）：
      A. 30m 反向 + (4h 顶背离 OR 15m 也反向)
      B. 30m 反向 + 15m 反向 + 5m 也反向（三级共振，高确定性出货）

    继续持有：30m 同向（走完一波 30m 行情）
    等待观察：30m 混乱
    """
    from utils.notifier import send_position_closed

    try:
        df_30m     = client.get_klines(symbol, "30m", settings.M30_KLINE_LIMIT)
        df_15m     = client.get_klines(symbol, "15m", settings.M15_KLINE_LIMIT)
        ma_dir_30m = _ma_convergence_direction(df_30m)
        ma_dir_15m = _ma_convergence_direction(df_15m)
    except Exception as e:
        logger.warning(f"[{symbol}] 上轨处理获取 30m/15m K 线失败: {e}")
        return

    # 5m 微观确认（获取失败不阻断流程）
    ma_dir_5m = "MIXED"
    try:
        df_5m     = client.get_klines(symbol, "5m", settings.M5_KLINE_LIMIT)
        ma_dir_5m = _ma_convergence_direction(df_5m)
    except Exception:
        pass

    # 4h 背离额外确认
    div_4h = "NONE"
    try:
        df_4h  = client.get_klines(symbol, "4h", settings.H4_KLINE_LIMIT)
        div_4h = _detect_macd_divergence(df_4h)
    except Exception:
        pass

    entry = profile.get("entry_price", 0)

    is_reverse_30m = (side == "LONG" and ma_dir_30m == "DOWN") or \
                     (side == "SHORT" and ma_dir_30m == "UP")
    is_same_30m    = (side == "LONG" and ma_dir_30m == "UP") or \
                     (side == "SHORT" and ma_dir_30m == "DOWN")

    if is_reverse_30m:
        if side == "LONG":
            confirm_a  = div_4h == "BEARISH" or ma_dir_15m in ("DOWN", "CONVERGING")
            confirm_5m = ma_dir_5m in ("DOWN", "CONVERGING")
            confirm_b  = ma_dir_15m in ("DOWN", "CONVERGING") and confirm_5m
        else:
            confirm_a  = div_4h == "BULLISH" or ma_dir_15m in ("UP", "CONVERGING")
            confirm_5m = ma_dir_5m in ("UP", "CONVERGING")
            confirm_b  = ma_dir_15m in ("UP", "CONVERGING") and confirm_5m

        if confirm_a or confirm_b:
            trigger = "15m+5m三级共振" if (confirm_b and not confirm_a) else "顶背离/15m确认"
            logger.info(
                f"[{symbol}] 到达{'上' if side=='LONG' else '下'}轨 + 30m反向 + {trigger} → 出货！"
                f" 30m={ma_dir_30m} 15m={ma_dir_15m} 5m={ma_dir_5m} 4h背离={div_4h}"
            )
            _cancel_orders(client, symbol, orders, _TP_TYPES, "upper: confirmed exit")
            if _market_close(client, symbol, side, qty, "upper_take_profit"):
                pnl_est = (mark - entry) * qty if side == "LONG" else (entry - mark) * qty
                send_position_closed(symbol, side, entry, mark, pnl_est, "上轨出货")
        else:
            logger.info(
                f"[{symbol}] 到达{'上' if side=='LONG' else '下'}轨 + 30m反向，等 15m/5m 确认"
                f" 30m={ma_dir_30m} 15m={ma_dir_15m} 5m={ma_dir_5m} 4h背离={div_4h}"
            )

    elif is_same_30m:
        logger.info(
            f"[{symbol}] 到达{'上' if side=='LONG' else '下'}轨 + 30m仍同向 → 继续持有，走完 30m 行情"
            f" 30m={ma_dir_30m}"
        )

    else:
        logger.info(
            f"[{symbol}] 到达{'上' if side=='LONG' else '下'}轨 + 30m方向混乱({ma_dir_30m}) → 保持观察"
        )


# ═════════════════════════════════════════════════════════
# 主入口
# ═════════════════════════════════════════════════════════

def ensure_sl_orders(client: BinanceClient, positions: dict) -> None:
    """
    动态止损守护主函数。每轮扫描调用一次。

    流程：
      1. 获取 risk_profile（4h BB 位置 + MA60 止损价）
      2. 确保 MA60 止损单存在且正确（只收紧）
      3. 乌云盖顶预警 → 额外收紧止损
      4. 按 BB 位置执行出场决策
    """
    for symbol, pos in positions.items():
        side  = pos["side"]
        qty   = pos["quantity"]
        entry = pos["entry_price"]

        if entry <= 0:
            logger.warning(f"[{symbol}] 入场价为 0，跳过检查")
            continue

        try:
            mark    = client.get_mark_price(symbol)
            profile = get_risk_profile(client, symbol, side, entry, mark)
            orders  = client.get_open_orders(symbol)
        except Exception as e:
            logger.error(f"[{symbol}] 动态风控检查失败，跳过本次检查: {e}")
            continue

        profile["entry_price"] = entry   # 注入入场价供出场函数使用
        mode     = profile["mode"]
        sl_price = profile["sl_price"]

        logger.info(
            f"[{symbol}] 模式={mode} | "
            f"MA60止损={sl_price:.6f} mark={mark:.6f} "
            f"浪数={profile['waves']} 乌云={profile['rainbow']}"
        )

        # ① MA60 止损（只收紧，生命线）
        if not _ensure_stop(client, symbol, side, qty, orders, sl_price, mark, mode):
            continue   # 已平仓，不再处理止盈

        # ① 之后重新获取挂单列表，避免后续步骤用到陈旧数据
        try:
            orders = client.get_open_orders(symbol)
        except Exception:
            pass  # 获取失败则继续用旧数据，不阻断流程

        # ② 乌云盖顶 → 额外收紧止损（心法第19条）
        if profile["rainbow"] and mode != MODE_UPPER:
            logger.warning(f"[{symbol}] 乌云盖顶，提前收紧止损至当前价 1% 内")
            tight_sl  = mark * (0.99 if side == "LONG" else 1.01)
            better_sl = max(sl_price, tight_sl) if side == "LONG" else min(sl_price, tight_sl)
            if better_sl != sl_price:
                _ensure_stop(client, symbol, side, qty, orders, better_sl, mark, "RAINBOW_TIGHTEN")

        # ③ UPPER 模式锁利止损（关键）
        #    到达出货区时，止损随价格动态收紧至当前价 ±UPPER_LOCK_BUFFER_PCT
        #    防止 SL Guard 两次执行窗口期（最长 5 分钟）内急速反转导致利润归零
        if mode == MODE_UPPER and entry > 0:
            if side == "LONG":
                profit_pct = (mark - entry) / entry
                lock_sl    = mark * (1 - settings.UPPER_LOCK_BUFFER_PCT)
                better_sl  = max(sl_price, lock_sl)
            else:
                profit_pct = (entry - mark) / entry
                lock_sl    = mark * (1 + settings.UPPER_LOCK_BUFFER_PCT)
                better_sl  = min(sl_price, lock_sl)

            if profit_pct >= settings.UPPER_LOCK_MIN_PROFIT and better_sl != sl_price:
                logger.info(
                    f"[{symbol}] UPPER 锁利止损 | 浮盈={profit_pct:.1%} "
                    f"lock_sl={better_sl:.6f}（原={sl_price:.6f}）"
                )
                _ensure_stop(client, symbol, side, qty, orders, better_sl, mark, "UPPER_LOCK")

        # ④ 出场决策（按 BB 位置）
        if mode == MODE_HOLDING:
            # 上涨途中：撤掉所有止盈单，握紧筹码（心法第4条）
            _cancel_orders(client, symbol, orders, _TP_TYPES, "holding: no TP, hold tight")

        elif mode == MODE_MIDDLE:
            # 踩中轨：缩1周期判断
            _handle_middle(client, symbol, side, qty, orders, mark, profile)

        elif mode == MODE_UPPER:
            # 到达上/下轨：缩2周期判断出货点
            _handle_upper(client, symbol, side, qty, orders, mark, profile)
