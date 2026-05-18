"""
持仓风控模块（基于布林带 + MA60）

三种持仓状态（按价格相对 4h 布林带的位置）：
  HOLDING : 上涨途中（价格未触中轨），握紧筹码，不挂止盈
  MIDDLE  : 踩到中轨，缩1周期（→1h）确认方向
  UPPER   : 到达上轨（多头）/ 下轨（空头），缩2周期（→30m）确认出货点

止损基准：4h MA60（生命线，跌破即走废）
"""

from config import settings
from strategy.bb_ma_strategy import (
    _calc_bb,
    _bb_position,
    _count_waves,
    _bb_rainbow,
)
from utils.logger import logger


MODE_HOLDING = "HOLDING"
MODE_MIDDLE  = "MIDDLE"
MODE_UPPER   = "UPPER"


def get_risk_profile(client, symbol: str, side: str, entry_price: float, mark: float,
                     is_breakout: bool = False) -> dict:
    """
    构建当前持仓的风控画像。

    参数：
      client       : BinanceClient
      symbol       : 交易对
      side         : 'LONG' / 'SHORT'
      entry_price  : 建仓均价
      mark         : 当前标记价格
      is_breakout  : 突破品种（保留参数，目前与常规品种处理一致）

    返回 dict 包含：
      mode       : HOLDING / MIDDLE / UPPER
      sl_price   : 止损价（4h MA60）
      bb_upper/mid/lower : 布林带三轨
      ma60       : 4h MA60 值
      waves      : 已完成的波数
      rainbow    : 是否出现乌云盖顶
    """
    try:
        df_4h = client.get_klines(symbol, "4h", settings.H4_KLINE_LIMIT)
    except Exception as e:
        logger.error(f"[{symbol}] risk_profile 获取 4h K 线失败: {e}")
        return _fallback_profile(symbol, side, entry_price, mark)

    if len(df_4h) < 62:
        logger.warning(f"[{symbol}] 4h K 线数据不足，使用兜底风控")
        return _fallback_profile(symbol, side, entry_price, mark)

    upper, mid, lower = _calc_bb(df_4h)
    ma60    = float(df_4h["close"].rolling(60).mean().iloc[-2])
    bb_pos  = _bb_position(df_4h, mark)
    waves   = _count_waves(df_4h)
    rainbow = _bb_rainbow(df_4h)

    # 止损基准：4h MA60（心法第9条）
    sl_price = ma60

    # BB 位置 → 持仓模式
    # 多头：UPPER=上轨出货区，MIDDLE=踩中轨观察，其余=持有
    # 空头：LOWER=下轨出货区（对应空头的"上轨"），MIDDLE=踩中轨观察，其余=持有
    if side == "LONG":
        if bb_pos == "UPPER":
            mode = MODE_UPPER
        elif bb_pos == "MIDDLE":
            mode = MODE_MIDDLE
        else:
            mode = MODE_HOLDING
    else:  # SHORT
        if bb_pos == "LOWER":
            mode = MODE_UPPER    # 空头到达下轨，对应"出货区"
        elif bb_pos == "MIDDLE":
            mode = MODE_MIDDLE
        else:
            mode = MODE_HOLDING

    logger.debug(
        f"[{symbol}] risk_profile | mode={mode} ma60={ma60:.6f} "
        f"bb_pos={bb_pos} waves={waves} rainbow={rainbow}"
    )

    return {
        "symbol":    symbol,
        "side":      side,
        "mode":      mode,
        "sl_price":  sl_price,
        "bb_upper":  float(upper.iloc[-2]),
        "bb_mid":    float(mid.iloc[-2]),
        "bb_lower":  float(lower.iloc[-2]),
        "ma60":      ma60,
        "waves":     waves,
        "rainbow":   rainbow,
    }


def _fallback_profile(symbol: str, side: str, entry_price: float, mark: float) -> dict:
    """K 线获取失败时的兜底风控：固定止损 1.5%，HOLDING 模式"""
    sl_pct   = 0.015
    sl_price = entry_price * (1 - sl_pct) if side == "LONG" else entry_price * (1 + sl_pct)
    return {
        "symbol":    symbol,
        "side":      side,
        "mode":      MODE_HOLDING,
        "sl_price":  sl_price,
        "bb_upper":  0.0,
        "bb_mid":    0.0,
        "bb_lower":  0.0,
        "ma60":      0.0,
        "waves":     0,
        "rainbow":   False,
    }
