"""
布林带 + 多周期均线 + MACD 背离 信号模块
基于 27 条职业交易心法实现

信号层级：
  月线/周线 → 超大背景（缓存）
      ↓
  日线 → 大方向（均线重合 + MACD 背离）
      ↓
  4小时 → 波段信号（均线 + BB口开 + 站稳MA60）
      ↓
  1小时 → 入场确认（方向一致 + 站稳MA60）
      ↓
  30分钟 → 辅助确认（加分项）
"""

import time

from config import settings
from utils.logger import logger

SIGNAL_LONG  = "LONG"
SIGNAL_SHORT = "SHORT"
SIGNAL_HOLD  = "HOLD"

# ─────────────────────────────────────────────────────────
# 周线/月线超大方向缓存（减少 API 调用）
# ─────────────────────────────────────────────────────────
_super_trend_cache: dict[str, tuple[float, str]] = {}  # {symbol: (timestamp, trend)}


# ═════════════════════════════════════════════════════════
# 一、基础指标计算
# ═════════════════════════════════════════════════════════

def _calc_bb(df, period=None, std=None):
    """计算布林带，返回 (upper, mid, lower)"""
    period = period or settings.BB_PERIOD
    std    = std    or settings.BB_STD
    mid    = df["close"].rolling(period).mean()
    sigma  = df["close"].rolling(period).std()
    return mid + std * sigma, mid, mid - std * sigma


def _calc_macd(df):
    """计算 MACD，返回 (macd_line, signal_line, histogram)"""
    ema_fast = df["close"].ewm(span=settings.MACD_FAST, adjust=False).mean()
    ema_slow = df["close"].ewm(span=settings.MACD_SLOW, adjust=False).mean()
    macd     = ema_fast - ema_slow
    signal   = macd.ewm(span=settings.MACD_SIGNAL_PERIOD, adjust=False).mean()
    hist     = macd - signal
    return macd, signal, hist


def _find_local_extrema(series, window: int, mode: str) -> list[int]:
    """无 scipy 的局部极值检测，返回极值点的索引列表"""
    indices = []
    arr = list(series)
    for i in range(window, len(arr) - window):
        segment = arr[i - window: i + window + 1]
        target  = min(segment) if mode == "min" else max(segment)
        if arr[i] == target:
            indices.append(i)
    return indices


# ═════════════════════════════════════════════════════════
# 二、核心判断函数（算法化的心法概念）
# ═════════════════════════════════════════════════════════

def _is_standing_above_ma60(df, n: int | None = None, wick_tolerance: float | None = None) -> bool:
    """
    站稳 MA60（心法第16、17、23、24条）
    同时满足：
      1. 最近 n 根已收盘 K 线的收盘价均 > MA60
      2. 最近 n 根 K 线的最低价 >= MA60 × (1 - wick_tolerance)
      3. MA60 斜率向上（最新 > 3根前）
    """
    n              = n              if n              is not None else settings.MA_STAND_BARS
    wick_tolerance = wick_tolerance if wick_tolerance is not None else settings.MA_STAND_WICK_TOL

    close = df["close"]
    low   = df["low"]
    ma60  = close.rolling(60).mean()

    if len(df) < 60 + n + 5:
        return False

    recent_close = close.iloc[-n - 1: -1]
    recent_low   = low.iloc[-n - 1: -1]
    recent_ma60  = ma60.iloc[-n - 1: -1]

    above_close = all(
        float(recent_close.iloc[i]) > float(recent_ma60.iloc[i]) for i in range(n)
    )
    wick_ok = all(
        float(recent_low.iloc[i]) >= float(recent_ma60.iloc[i]) * (1 - wick_tolerance)
        for i in range(n)
    )
    slope_up = float(ma60.iloc[-2]) > float(ma60.iloc[-5])

    return above_close and wick_ok and slope_up


def _is_standing_below_ma60(df, n: int | None = None, wick_tolerance: float | None = None) -> bool:
    """
    站稳 MA60 下方（空头对称版）
    同时满足：
      1. 最近 n 根收盘价均 < MA60
      2. 最近 n 根最高价 <= MA60 × (1 + wick_tolerance)
      3. MA60 斜率向下
    """
    n              = n              if n              is not None else settings.MA_STAND_BARS
    wick_tolerance = wick_tolerance if wick_tolerance is not None else settings.MA_STAND_WICK_TOL

    close = df["close"]
    high  = df["high"]
    ma60  = close.rolling(60).mean()

    if len(df) < 60 + n + 5:
        return False

    recent_close = close.iloc[-n - 1: -1]
    recent_high  = high.iloc[-n - 1: -1]
    recent_ma60  = ma60.iloc[-n - 1: -1]

    below_close = all(
        float(recent_close.iloc[i]) < float(recent_ma60.iloc[i]) for i in range(n)
    )
    wick_ok = all(
        float(recent_high.iloc[i]) <= float(recent_ma60.iloc[i]) * (1 + wick_tolerance)
        for i in range(n)
    )
    slope_down = float(ma60.iloc[-2]) < float(ma60.iloc[-5])

    return below_close and wick_ok and slope_down


def _ma_convergence_direction(df) -> str:
    """
    均线重合选方向（心法第1、2、3、26条）
    返回：'UP' / 'DOWN' / 'CONVERGING'（重合区未分叉）/ 'MIXED'
    """
    if len(df) < 62:
        return "MIXED"

    close = df["close"]
    ma5  = float(close.rolling(5).mean().iloc[-2])
    ma10 = float(close.rolling(10).mean().iloc[-2])
    ma30 = float(close.rolling(30).mean().iloc[-2])
    ma60 = float(close.rolling(60).mean().iloc[-2])

    spread = max(ma5, ma10, ma30, ma60) - min(ma5, ma10, ma30, ma60)
    in_convergence_zone = (ma60 > 0) and (spread / ma60 < settings.MA_CONVERGENCE_PCT)

    if ma5 > ma10 > ma30 > ma60:
        return "UP"
    if ma5 < ma10 < ma30 < ma60:
        return "DOWN"
    if in_convergence_zone:
        return "CONVERGING"
    return "MIXED"


def _bb_position(df, mark: float) -> str:
    """
    价格相对布林带位置（心法第3、4、5、6条）
    返回：'UPPER' / 'LOWER' / 'MIDDLE' / 'TRENDING'
    """
    if len(df) < settings.BB_PERIOD + 2:
        return "TRENDING"

    upper, mid, lower = _calc_bb(df)
    u = float(upper.iloc[-2])
    m = float(mid.iloc[-2])
    l = float(lower.iloc[-2])

    if mark >= u * (1 - settings.BB_UPPER_TOUCH_PCT):
        return "UPPER"
    if mark <= l * (1 + settings.BB_UPPER_TOUCH_PCT):
        return "LOWER"
    if abs(mark - m) / m <= settings.BB_MIDDLE_TOUCH_PCT:
        return "MIDDLE"
    return "TRENDING"


def _bb_expanding(df, lookback: int = 10) -> str:
    """
    布林口开方向（心法第2、4条）
    宽度扩张 > BB_EXPAND_THRESHOLD 且连续 3 根递增 = 开口
    返回：'UP' / 'DOWN' / 'SQUEEZE'
    """
    if len(df) < lookback + settings.BB_PERIOD + 5:
        return "SQUEEZE"

    upper, mid, lower = _calc_bb(df)
    width_now  = float(upper.iloc[-2]  - lower.iloc[-2])
    width_prev = float(upper.iloc[-2 - lookback] - lower.iloc[-2 - lookback])
    close_v    = float(df["close"].iloc[-2])
    mid_v      = float(mid.iloc[-2])

    widths = [float(upper.iloc[-2 - i] - lower.iloc[-2 - i]) for i in range(3)]
    is_expanding = (
        widths[0] > widths[1] > widths[2]
        and width_prev > 0
        and width_now > width_prev * (1 + settings.BB_EXPAND_THRESHOLD)
    )

    if is_expanding:
        return "UP" if close_v > mid_v else "DOWN"
    return "SQUEEZE"


def _bb_rainbow(df) -> bool:
    """
    乌云盖顶检测（心法第19条）
    布林上轨出现弧顶（先涨后跌的倒U形）+ 布林带收口
    """
    n = settings.BB_RAINBOW_BARS
    if len(df) < n + settings.BB_PERIOD + 5:
        return False

    upper, _, lower = _calc_bb(df)
    recent_upper = [float(upper.iloc[-2 - i]) for i in range(n)]  # 从新到旧

    peak_idx = recent_upper.index(max(recent_upper))
    arc_top  = 1 <= peak_idx <= n - 2   # 最高点在中间位置（不是两端）

    widths     = [float(upper.iloc[-2 - i] - lower.iloc[-2 - i]) for i in range(n)]
    collapsing = all(widths[i] <= widths[i + 1] for i in range(3))  # 最近3根收口

    return arc_top and collapsing


def _detect_macd_divergence(df, lookback: int | None = None, window: int | None = None) -> str:
    """
    MACD 二次底/顶背离（心法第1条）
    返回：'BULLISH'（底背离）/ 'BEARISH'（顶背离）/ 'NONE'
    """
    lookback = lookback or settings.DIVERGENCE_LOOKBACK
    window   = window   or settings.DIVERGENCE_WINDOW

    if len(df) < lookback + window * 2 + settings.MACD_SLOW + settings.MACD_SIGNAL_PERIOD:
        return "NONE"

    _, _, hist = _calc_macd(df)
    prices = df["close"].iloc[-lookback:]
    hists  = hist.iloc[-lookback:]

    lows  = _find_local_extrema(prices, window, "min")
    highs = _find_local_extrema(prices, window, "max")

    # 底背离：价格创新低，MACD 柱状图未创新低
    if len(lows) >= 2:
        i1, i2 = lows[-2], lows[-1]
        if (float(prices.iloc[i2]) < float(prices.iloc[i1])
                and float(hists.iloc[i2]) > float(hists.iloc[i1])):
            return "BULLISH"

    # 顶背离：价格创新高，MACD 柱状图未创新高
    if len(highs) >= 2:
        i1, i2 = highs[-2], highs[-1]
        if (float(prices.iloc[i2]) > float(prices.iloc[i1])
                and float(hists.iloc[i2]) < float(hists.iloc[i1])):
            return "BEARISH"

    return "NONE"


def _macd_golden_cross(df) -> bool:
    """MACD 金叉：MACD 线从下方穿越信号线"""
    if len(df) < settings.MACD_SLOW + settings.MACD_SIGNAL_PERIOD + 3:
        return False
    macd, sig, _ = _calc_macd(df)
    return (float(macd.iloc[-2]) > float(sig.iloc[-2])
            and float(macd.iloc[-3]) <= float(sig.iloc[-3]))


def _count_waves(df) -> int:
    """
    数浪计数（心法第12条）
    一波 = BB 口开（扩张）→ 价格回踩中轨
    返回：最近完成的波数（0~3+）
    """
    if len(df) < 60:
        return 0

    upper, mid, lower = _calc_bb(df)
    close  = df["close"]
    waves  = 0
    in_wave    = False
    peak_width = 0.0

    for i in range(settings.BB_PERIOD + 5, len(df) - 1):
        w      = float(upper.iloc[i] - lower.iloc[i])
        w_prev = float(upper.iloc[i - 1] - lower.iloc[i - 1])
        c      = float(close.iloc[i])
        m      = float(mid.iloc[i])

        if not in_wave and w_prev > 0 and w > w_prev * 1.05:
            in_wave    = True
            peak_width = w

        if in_wave:
            peak_width = max(peak_width, w)
            # 价格回踩中轨 + 宽度开始收缩 = 完成一波
            if abs(c - m) / m < 0.015 and peak_width > 0 and w < peak_width * 0.85:
                waves     += 1
                in_wave    = False
                peak_width = 0.0

    return waves


def _check_crash_warning(df) -> bool:
    """
    大跌预警（心法第21条）
    四条件同时满足：
      1. 近期急跌至下轨
      2. 急涨反弹至中轨
      3. 当前收盘未能站稳中轨
      4. MACD 未金叉
    """
    if len(df) < settings.BB_PERIOD + 15:
        return False

    upper, mid, lower = _calc_bb(df)

    LOOKBACK   = 10
    recent_low  = min(float(df["low"].iloc[-2 - i])  for i in range(LOOKBACK))
    recent_high = max(float(df["high"].iloc[-2 - i]) for i in range(LOOKBACK))
    curr_close  = float(df["close"].iloc[-2])
    curr_mid    = float(mid.iloc[-2])
    curr_lower  = float(lower.iloc[-2])

    c1 = recent_low  <= curr_lower * 1.01    # 急跌触下轨
    c2 = recent_high >= curr_mid   * 0.99    # 急涨至中轨
    c3 = curr_close  <  curr_mid             # 未站稳中轨
    c4 = not _macd_golden_cross(df)          # MACD 未金叉

    return c1 and c2 and c3 and c4


def _detect_reversal_pattern(df) -> str:
    """
    拐头形态识别（心法第23条）
    返回：'DOOR'（画门）/ 'U'（画U）/ 'NONE'
    """
    if len(df) < 70:
        return "NONE"

    ma_dir       = _ma_convergence_direction(df)
    _, _, lower  = _calc_bb(df)
    LOOKBACK     = 5

    if ma_dir == "UP":
        # 画门：均线向上后急跌触下轨，且未重新站稳 MA60
        recent_lows = [float(df["low"].iloc[-2 - i]) for i in range(LOOKBACK)]
        hit_lower   = any(
            recent_lows[i] <= float(lower.iloc[-2 - i]) * 1.005
            for i in range(LOOKBACK)
        )
        if hit_lower and not _is_standing_above_ma60(df, n=2):
            return "DOOR"

    if ma_dir == "DOWN":
        # 画U：均线向下后突然站稳 MA60 上方
        if _is_standing_above_ma60(df, n=2):
            return "U"

    return "NONE"


# ═════════════════════════════════════════════════════════
# 三、多周期信号层级
# ═════════════════════════════════════════════════════════

def _get_super_trend(client, symbol: str) -> str:
    """
    周线超大方向（心法第2、10、22条）
    返回：'BULL' / 'BEAR' / 'NEUTRAL'
    """
    try:
        df_w = client.get_klines(symbol, "1w", settings.WEEKLY_KLINE_LIMIT)
        if len(df_w) < 62:
            return "NEUTRAL"

        weekly_dir    = _ma_convergence_direction(df_w)
        ma60_w        = float(df_w["close"].rolling(60).mean().iloc[-2])
        weekly_ma60_ok = float(df_w["close"].iloc[-2]) > ma60_w

        if weekly_dir == "UP" or weekly_ma60_ok:
            return "BULL"
        if weekly_dir == "DOWN":
            return "BEAR"
        return "NEUTRAL"
    except Exception as e:
        logger.warning(f"[{symbol}] 周线超大方向获取失败，返回 NEUTRAL: {e}")
        return "NEUTRAL"


def _get_super_trend_cached(client, symbol: str) -> str:
    """周线方向带缓存（每 WEEKLY_CACHE_SEC 刷新一次）"""
    now = time.time()
    cached = _super_trend_cache.get(symbol)
    if cached and now - cached[0] < settings.WEEKLY_CACHE_SEC:
        return cached[1]
    trend = _get_super_trend(client, symbol)
    _super_trend_cache[symbol] = (now, trend)
    return trend


def _get_daily_bias(df_day) -> str:
    """
    日线大方向（心法第1、2、9条）
    返回：'UP' / 'DOWN' / 'NONE'
    """
    if len(df_day) < 62:
        return "NONE"

    ma60_val = float(df_day["close"].rolling(60).mean().iloc[-2])
    close    = float(df_day["close"].iloc[-2])
    ma_dir   = _ma_convergence_direction(df_day)
    div      = _detect_macd_divergence(df_day)

    # 1. 完整多头排列 + 站稳 MA60
    if ma_dir == "UP" and close > ma60_val:
        return "UP"
    # 2. 完整空头排列 + 在 MA60 下
    if ma_dir == "DOWN" and close < ma60_val:
        return "DOWN"
    # 3. 重合区内靠 MACD 背离兜底
    if ma_dir in ("CONVERGING", "MIXED"):
        if div == "BULLISH" and close > ma60_val:
            return "UP"
        if div == "BEARISH" and close < ma60_val:
            return "DOWN"
    return "NONE"


def _get_4h_signal(df_4h, daily_bias: str, super_trend: str) -> str:
    """
    4小时波段信号（心法第2、3、16条）
    做多：周线/日线不反对 + 4h站MA60 + (均线UP或MACD底背离) + BB口开
    做空：周线/日线不反对 + 4h破MA60 + (均线DOWN或MACD顶背离) + BB口开
    """
    if len(df_4h) < 62:
        return SIGNAL_HOLD

    ma_dir   = _ma_convergence_direction(df_4h)
    bb_dir   = _bb_expanding(df_4h)
    bb_pos   = _bb_position(df_4h, float(df_4h["close"].iloc[-2]))
    div      = _detect_macd_divergence(df_4h)
    ma60_val = float(df_4h["close"].rolling(60).mean().iloc[-2])
    close    = float(df_4h["close"].iloc[-2])

    # MA60 距离校验：入场时价格不能离 MA60 太远（超过 15% 说明行情已走了大半）
    # MACD 底背离抄底例外（心法第1条：下轨底背离是有效抄底信号）
    ma60_dist_pct = abs(close - ma60_val) / ma60_val if ma60_val > 0 else 0
    too_far_from_ma60 = ma60_dist_pct > 0.15

    # SQUEEZE 只允许在有明确 MACD 背离时入场（防止震荡假信号，心法第1条）
    bb_long_ok  = bb_dir == "UP" or (bb_dir == "SQUEEZE" and div == "BULLISH")
    bb_short_ok = bb_dir == "DOWN" or (bb_dir == "SQUEEZE" and div == "BEARISH")

    long_ok = (
        super_trend != "BEAR"
        and daily_bias != "DOWN"
        and close > ma60_val
        and bb_pos not in ("UPPER",)           # 不在布林上轨追多（那是出货区，心法第5条）
        and not too_far_from_ma60              # 价格未偏离 MA60 过远（行情已走大半不追）
        and (ma_dir in ("UP", "CONVERGING") or div == "BULLISH")
        and bb_long_ok
        and _is_standing_above_ma60(df_4h)
    )
    short_ok = (
        super_trend != "BULL"
        and daily_bias != "UP"
        and close < ma60_val
        and bb_pos not in ("LOWER",)           # 不在布林下轨追空（那是空头出货区，心法第20条）
        and not too_far_from_ma60
        and (ma_dir in ("DOWN", "CONVERGING") or div == "BEARISH")
        and bb_short_ok
        and _is_standing_below_ma60(df_4h)
    )

    if long_ok:
        return SIGNAL_LONG
    if short_ok:
        return SIGNAL_SHORT
    return SIGNAL_HOLD


def _check_breakout_ma60(df_4h) -> str:
    """
    无预兆 MA60 突破追多/追空（心法第16条）
    前根在 MA60 另一侧，当根收盘越过 MA60 并站稳
    """
    if len(df_4h) < 65:
        return SIGNAL_HOLD

    prev_close = float(df_4h["close"].iloc[-3])
    curr_close = float(df_4h["close"].iloc[-2])
    ma60       = float(df_4h["close"].rolling(60).mean().iloc[-2])

    # 突破后价格距 MA60 不超过 5%（防止追涨刚突破后已跑远的情况）
    dist_pct = abs(curr_close - ma60) / ma60 if ma60 > 0 else 1
    if prev_close < ma60 <= curr_close and dist_pct <= 0.05 and _is_standing_above_ma60(df_4h, n=2):
        return SIGNAL_LONG
    if prev_close > ma60 >= curr_close and dist_pct <= 0.05 and _is_standing_below_ma60(df_4h, n=2):
        return SIGNAL_SHORT
    return SIGNAL_HOLD


def _confirm_entry(df_1h, df_30m, direction: str, df_15m=None) -> bool:
    """
    三层入场确认（心法第2、7、16、24条）

    层级结构：
      1h  ：必须站稳 MA60（主确认，不通过直接拒绝）
      30m ：不得明确反向（方向过滤，明确 DOWN/UP 反向则拒绝）
      15m ：不得明确反向（微观过滤，比 30m 更敏感的最后防线）

    设计原则：
      - 30m/15m 只需"不明确反向"，即 CONVERGING/MIXED/同向 均通过
      - 避免追求完美对齐导致过度过滤
    """
    if len(df_1h) < 62:
        return False

    ma60_1h  = float(df_1h["close"].rolling(60).mean().iloc[-2])
    close_1h = float(df_1h["close"].iloc[-2])

    # 层1：1h 必须确认（站稳 MA60，方向一致）
    if direction == SIGNAL_LONG:
        if not (close_1h > ma60_1h and _is_standing_above_ma60(df_1h)):
            return False
    else:
        if not (close_1h < ma60_1h and _is_standing_below_ma60(df_1h)):
            return False

    # 层2：30m 不得明确反向（心法第7条：中轨缩1周期）
    if df_30m is not None and len(df_30m) >= 32:
        ma_30m = _ma_convergence_direction(df_30m)
        if direction == SIGNAL_LONG and ma_30m == "DOWN":
            logger.debug(f"入场确认 | 30m 明确反向({ma_30m})，拒绝 {direction}")
            return False
        if direction == SIGNAL_SHORT and ma_30m == "UP":
            logger.debug(f"入场确认 | 30m 明确反向({ma_30m})，拒绝 {direction}")
            return False

    # 层3：15m 不得明确反向（微观过滤，心法第7条：上下轨缩2周期）
    if df_15m is not None and len(df_15m) >= 32:
        ma_15m = _ma_convergence_direction(df_15m)
        if direction == SIGNAL_LONG and ma_15m == "DOWN":
            logger.debug(f"入场确认 | 15m 明确反向({ma_15m})，拒绝 {direction}")
            return False
        if direction == SIGNAL_SHORT and ma_15m == "UP":
            logger.debug(f"入场确认 | 15m 明确反向({ma_15m})，拒绝 {direction}")
            return False

    return True


# ═════════════════════════════════════════════════════════
# 四、主信号入口
# ═════════════════════════════════════════════════════════

def get_signal(client, symbol: str, cfg: dict) -> str:
    """
    主信号函数：周线 → 日线 → 4h → 安全过滤 → 1h+30m+15m 层级过滤
    返回：'LONG' / 'SHORT' / 'HOLD'

    懒加载策略：
      - 日线 + 4h 始终获取（所有品种）
      - 1h + 30m + 15m 仅在 4h 有信号且通过安全过滤后才获取
      - 减少约 60% 的 API 调用（150 品种 × 2 vs × 5）
    """
    funding_rate = cfg.get("funding_rate", 0.0)

    # ── 层级一/二：周线超大 + 日线大方向（始终获取）──────────────
    try:
        df_day = client.get_klines(symbol, "1d", settings.DAILY_KLINE_LIMIT)
        df_4h  = client.get_klines(symbol, "4h", settings.H4_KLINE_LIMIT)
    except Exception as e:
        logger.warning(f"[{symbol}] 日线/4h K 线获取失败: {e}")
        return SIGNAL_HOLD

    super_trend = _get_super_trend_cached(client, symbol)
    daily_bias  = _get_daily_bias(df_day)

    # ── 层级三：4h 波段信号 ───────────────────────────────────────
    signal_4h = _get_4h_signal(df_4h, daily_bias, super_trend)
    if signal_4h == SIGNAL_HOLD:
        signal_4h = _check_breakout_ma60(df_4h)
    if signal_4h == SIGNAL_HOLD:
        return SIGNAL_HOLD

    # ── 安全过滤（不需要小周期，提前剔除节省 API 调用）─────────────
    if signal_4h == SIGNAL_LONG and _bb_rainbow(df_4h):
        logger.info(f"[{symbol}] 4h 乌云盖顶，拒绝做多")
        return SIGNAL_HOLD
    if signal_4h == SIGNAL_LONG and _check_crash_warning(df_4h):
        logger.info(f"[{symbol}] 大跌预警触发，拒绝做多")
        return SIGNAL_HOLD
    if signal_4h == SIGNAL_LONG and funding_rate > settings.FUNDING_LONG_MAX:
        logger.info(f"[{symbol}] 资金费率过高 {funding_rate:.4%}，拒绝做多")
        return SIGNAL_HOLD
    if signal_4h == SIGNAL_SHORT and funding_rate < settings.FUNDING_SHORT_MIN:
        logger.info(f"[{symbol}] 资金费率过低 {funding_rate:.4%}，拒绝做空")
        return SIGNAL_HOLD

    # ── 懒加载：4h 有信号才拉小周期（减少无效请求）─────────────────
    try:
        df_1h  = client.get_klines(symbol, "1h",  settings.H1_KLINE_LIMIT)
        df_30m = client.get_klines(symbol, "30m", settings.M30_KLINE_LIMIT)
        df_15m = client.get_klines(symbol, "15m", settings.M15_KLINE_LIMIT)
    except Exception as e:
        logger.warning(f"[{symbol}] 小周期 K 线获取失败，返回 HOLD: {e}")
        return SIGNAL_HOLD

    # ── 层级四：1h + 30m + 15m 三层入场确认 ─────────────────────
    if not _confirm_entry(df_1h, df_30m, signal_4h, df_15m):
        logger.debug(f"[{symbol}] 4h={signal_4h} 小周期未确认，HOLD")
        return SIGNAL_HOLD

    logger.info(
        f"[{symbol}] 超大={super_trend} 日线={daily_bias} 4h={signal_4h} "
        f"资金费率={funding_rate:.4%} → {signal_4h}"
    )
    return signal_4h


# ═════════════════════════════════════════════════════════
# 五、辅助函数（供 risk_profile / sl_guard 调用）
# ═════════════════════════════════════════════════════════

def detect_first_bottom(client, symbol: str) -> str:
    """
    一次底逐级传导检测（心法第25条）
    5m→15m→30m→1h→4h→日线，小周期底背离 + 大周期金叉
    返回已确认的最高级别底部：'4h' / '1h' / '30m' / '15m' / 'NONE'
    """
    CHAIN = [
        ("5m",  settings.M5_KLINE_LIMIT,   "15m", settings.M15_KLINE_LIMIT),
        ("15m", settings.M15_KLINE_LIMIT,  "30m", settings.M30_KLINE_LIMIT),
        ("30m", settings.M30_KLINE_LIMIT,  "1h",  settings.H1_KLINE_LIMIT),
        ("1h",  settings.H1_KLINE_LIMIT,   "4h",  settings.H4_KLINE_LIMIT),
        ("4h",  settings.H4_KLINE_LIMIT,   "1d",  settings.DAILY_KLINE_LIMIT),
    ]
    confirmed = "NONE"
    for tf_cur, lim_cur, tf_next, lim_next in CHAIN:
        try:
            df_cur  = client.get_klines(symbol, tf_cur,  lim_cur)
            df_next = client.get_klines(symbol, tf_next, lim_next)
            if (_detect_macd_divergence(df_cur) == "BULLISH"
                    and _macd_golden_cross(df_next)):
                confirmed = tf_next
        except Exception:
            pass
    return confirmed


def is_healthy_uptrend(client, symbol: str) -> bool:
    """
    健康行情判断（心法第24条）
    所有主要周期收盘价均在各自 MA60 之上
    """
    check_periods = [
        ("15m", settings.M15_KLINE_LIMIT),
        ("30m", settings.M30_KLINE_LIMIT),
        ("1h",  settings.H1_KLINE_LIMIT),
        ("4h",  settings.H4_KLINE_LIMIT),
        ("1d",  settings.DAILY_KLINE_LIMIT),
    ]
    for tf, lim in check_periods:
        try:
            df   = client.get_klines(symbol, tf, lim)
            ma60 = df["close"].rolling(60).mean()
            if float(df["close"].iloc[-2]) < float(ma60.iloc[-2]):
                return False
        except Exception:
            return False
    return True
