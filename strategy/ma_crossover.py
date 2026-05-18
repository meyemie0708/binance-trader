import pandas as pd
from utils.logger import logger
from config import settings

SIGNAL_LONG = "LONG"
SIGNAL_SHORT = "SHORT"
SIGNAL_HOLD = "HOLD"


def _calc_rsi(series: pd.Series, period: int) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain / loss
    return (100 - 100 / (1 + rs)).fillna(50)


def _calc_mfi(df: pd.DataFrame, period: int) -> pd.Series:
    """MFI：量价加权动量，此处仅用于极端流动性异常过滤，不做方向判断。"""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    mf = tp * df["volume"]
    pos_mf = mf.where(tp > tp.shift(1), 0.0)
    neg_mf = mf.where(tp < tp.shift(1), 0.0)
    pos_sum = pos_mf.rolling(period).sum()
    neg_sum = neg_mf.rolling(period).sum()
    mfr = pos_sum / neg_sum.replace(0, float("inf"))
    return (100 - 100 / (1 + mfr)).fillna(50)


def _calc_net_flow_ratio(df: pd.DataFrame, period: int) -> pd.Series:
    """净主动买量比：taker_buy_base / volume 的滚动均值。"""
    ratio = df["taker_buy_base"] / df["volume"].replace(0, float("nan"))
    return ratio.rolling(period).mean().fillna(0.5)


def _calc_adx(df: pd.DataFrame, period: int) -> pd.Series:
    """ADX：趋势强度，与方向无关，使用 Wilder 平滑。"""
    high, low, close = df["high"], df["low"], df["close"]
    prev_high, prev_low, prev_close = high.shift(1), low.shift(1), close.shift(1)

    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low  - prev_close).abs(),
    ], axis=1).max(axis=1)

    up_move, down_move = high - prev_high, prev_low - low
    pos_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    neg_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)

    alpha = 1.0 / period
    tr_s     = tr.ewm(alpha=alpha, adjust=False).mean()
    pos_dm_s = pos_dm.ewm(alpha=alpha, adjust=False).mean()
    neg_dm_s = neg_dm.ewm(alpha=alpha, adjust=False).mean()

    pos_di = 100 * pos_dm_s / tr_s.replace(0, float("nan"))
    neg_di = 100 * neg_dm_s / tr_s.replace(0, float("nan"))
    dx = 100 * (pos_di - neg_di).abs() / (pos_di + neg_di).replace(0, float("nan"))
    return dx.ewm(alpha=alpha, adjust=False).mean().fillna(0)


def _get_oscillation_signal(df: pd.DataFrame, cfg: dict, symbol: str,
                            df_htf: pd.DataFrame | None = None) -> str:
    """震荡市均值回归信号：RSI 超卖/超买 + 布林带触边 + 1h EMA50 方向过滤。
    均值回归逻辑：价格在 EMA50 上方时空（回归中轨），在 EMA50 下方时多（回归中轨）。
    """
    rsi_period = cfg.get("rsi_period", settings.RSI_PERIOD)
    rsi        = _calc_rsi(df["close"], rsi_period)
    curr_rsi   = float(rsi.iloc[-2])
    curr_close = float(df["close"].iloc[-2])

    bb_period = cfg.get("osc_bb_period", settings.OSC_BB_PERIOD)
    bb_std    = cfg.get("osc_bb_std",    settings.OSC_BB_STD)
    ma        = df["close"].rolling(bb_period).mean()
    std       = df["close"].rolling(bb_period).std()
    upper     = float((ma + bb_std * std).iloc[-2])
    lower     = float((ma - bb_std * std).iloc[-2])

    oversold   = cfg.get("osc_rsi_oversold",   settings.OSC_RSI_OVERSOLD)
    overbought = cfg.get("osc_rsi_overbought",  settings.OSC_RSI_OVERBOUGHT)

    # 1h EMA50：判断价格在区间的位置，用于方向过滤
    htf_ema = None
    if df_htf is not None and len(df_htf) >= cfg.get("htf_ema_period", 50) + 5:
        _htf = df_htf.copy()
        _htf["ema"] = _htf["close"].ewm(span=cfg.get("htf_ema_period", 50), adjust=False).mean()
        htf_ema = float(_htf["ema"].iloc[-2])

    # 做多：价格在下轨附近（超卖）+ 价格在 EMA50 下方（区间下半段）
    if curr_rsi <= oversold and curr_close <= lower * 1.002:
        if htf_ema is not None and curr_close > htf_ema:
            logger.info(f"[{symbol}] 震荡做多过滤 | Close={curr_close:.6f} > 1h EMA50={htf_ema:.6f}，价格在区间上半段，拒绝做多")
            return SIGNAL_HOLD
        logger.info(
            f"[{symbol}] 震荡做多 | RSI={curr_rsi:.1f}≤{oversold}  "
            f"Close={curr_close:.6f}≤BB_lower={lower:.6f}"
        )
        return SIGNAL_LONG

    # 做空：价格在上轨附近（超买）+ 价格在 EMA50 上方（区间上半段）
    if curr_rsi >= overbought and curr_close >= upper * 0.998:
        if htf_ema is not None and curr_close < htf_ema:
            logger.info(f"[{symbol}] 震荡做空过滤 | Close={curr_close:.6f} < 1h EMA50={htf_ema:.6f}，价格在区间下半段，拒绝做空")
            return SIGNAL_HOLD
        logger.info(
            f"[{symbol}] 震荡做空 | RSI={curr_rsi:.1f}≥{overbought}  "
            f"Close={curr_close:.6f}≥BB_upper={upper:.6f}"
        )
        return SIGNAL_SHORT

    logger.debug(
        f"[{symbol}] 震荡无信号 | RSI={curr_rsi:.1f}  "
        f"Close={curr_close:.6f}  BB=[{lower:.6f}, {upper:.6f}]"
    )
    return SIGNAL_HOLD


def get_signal(df: pd.DataFrame, cfg: dict, df_htf: pd.DataFrame | None = None) -> str:
    """
    职责分层过滤策略：
      1h EMA50          → HTF 趋势方向（最先过滤，防止逆大趋势开仓）
      EMA9/21 金叉/死叉 → 趋势启动信号
      ADX 区间          → Regime 识别（过滤震荡 + 衰竭）
      RSI               → 动量方向确认（非对称阈值）
      成交量             → 放量突破确认
      MFI               → 极端流动性异常过滤（非方向判断）
      NFR               → 买卖盘力量比（非对称阈值）
    """
    n_short      = cfg["ma_short"]
    n_long       = cfg["ma_long"]
    rsi_period   = cfg["rsi_period"]
    vol_period   = cfg["volume_ma_period"]
    mfi_period   = cfg.get("mfi_period", 14)
    flow_period  = cfg.get("net_flow_period", 10)
    adx_period   = cfg.get("adx_period", 14)
    htf_period   = cfg.get("htf_ema_period", 50)
    symbol       = cfg["symbol"]

    min_required = max(n_long, rsi_period, vol_period, mfi_period, adx_period * 2) + 5
    if len(df) < min_required:
        logger.warning(f"[{symbol}] K 线数量不足（需 >{min_required} 根），信号为 HOLD")
        return SIGNAL_HOLD

    df = df.copy()
    df["ema_short"]      = df["close"].ewm(span=n_short, adjust=False).mean()
    df["ema_long"]       = df["close"].ewm(span=n_long,  adjust=False).mean()
    df["rsi"]            = _calc_rsi(df["close"], rsi_period)
    df["vol_ma"]         = df["volume"].rolling(vol_period).mean()
    df["mfi"]            = _calc_mfi(df, mfi_period)
    df["net_flow_ratio"] = _calc_net_flow_ratio(df, flow_period)
    df["adx"]            = _calc_adx(df, adx_period)

    prev = df.iloc[-3]
    curr = df.iloc[-2]

    prev_short, prev_long = prev["ema_short"], prev["ema_long"]
    curr_short, curr_long = curr["ema_short"], curr["ema_long"]
    curr_close      = float(curr["close"])
    curr_rsi        = curr["rsi"]
    curr_vol        = curr["volume"]
    curr_vol_ma     = curr["vol_ma"]
    curr_mfi        = curr["mfi"]
    curr_flow_ratio = curr["net_flow_ratio"]
    curr_adx        = curr["adx"]

    # ── HTF 趋势均线 ──────────────────────────────────────
    # 优先用 1h df_htf；若未提供则回退到 15m 长期均线（200周期）
    if df_htf is not None and len(df_htf) >= htf_period + 5:
        _htf = df_htf.copy()
        _htf["ema"] = _htf["close"].ewm(span=htf_period, adjust=False).mean()
        htf_ema  = float(_htf["ema"].iloc[-2])
        htf_desc = f"1h EMA{htf_period}"
    else:
        htf_ema  = float(df["close"].ewm(span=200, adjust=False).mean().iloc[-2])
        htf_desc = "15m EMA200(fallback)"

    # 白名单主流币使用更高的 ADX 门槛，避免震荡市假信号
    is_whitelist = symbol in settings.POSITION_LIMIT_WHITELIST
    adx_min       = settings.WHITELIST_ADX_MIN       if is_whitelist else cfg.get("adx_min", 20)
    adx_max       = cfg.get("adx_max", 40)
    adx_short_min = settings.WHITELIST_ADX_SHORT_MIN if is_whitelist else cfg.get("adx_short_min", 28)
    adx_short_max = cfg.get("adx_short_max", 60)
    rsi_long_min   = cfg.get("rsi_long_min", 48)
    rsi_short_max  = cfg.get("rsi_short_max", 45)
    mfi_long_min   = cfg.get("mfi_long_min", 35)
    mfi_short_max  = cfg.get("mfi_short_max", 65)
    nfr_long       = cfg.get("net_flow_long_threshold", 0.50)
    nfr_short      = cfg.get("net_flow_short_threshold", 0.45)

    logger.debug(
        f"[{symbol}] EMA{n_short}={curr_short:.4f}  EMA{n_long}={curr_long:.4f}  "
        f"{htf_desc}={htf_ema:.4f}  Close={curr_close:.4f}  "
        f"ADX={curr_adx:.1f}  RSI={curr_rsi:.1f}  MFI={curr_mfi:.1f}  "
        f"NFR={curr_flow_ratio:.3f}  Vol={curr_vol:.0f}(均{curr_vol_ma:.0f})"
    )

    # ── 震荡市：ADX < ADX_MIN 时切换为 RSI + 布林带策略 ──────
    if curr_adx < adx_min:
        logger.debug(f"[{symbol}] ADX={curr_adx:.1f} < {adx_min}，切换震荡信号策略")
        return _get_oscillation_signal(df, cfg, symbol, df_htf)

    # ── 金叉：做多 ──────────────────────────────────────────
    if prev_short < prev_long and curr_short > curr_long:

        # 0. HTF 趋势方向：收盘价须在 HTF 均线上方（中期趋势向上才做多）
        if curr_close < htf_ema:
            logger.info(f"[{symbol}] 金叉过滤 | Close={curr_close:.4f} < {htf_desc}={htf_ema:.4f}，逆大趋势，拒绝做多")
            return SIGNAL_HOLD

        # 1. Regime：ADX 区间过滤
        if curr_adx < adx_min:
            logger.info(f"[{symbol}] 金叉过滤 | ADX={curr_adx:.1f} < {adx_min}，震荡无趋势")
            return SIGNAL_HOLD
        if curr_adx > adx_max:
            logger.info(f"[{symbol}] 金叉过滤 | ADX={curr_adx:.1f} > {adx_max}，趋势衰竭尾段，拒绝追多")
            return SIGNAL_HOLD

        # 2. RSI：动量方向（宽进）
        if curr_rsi < rsi_long_min:
            logger.info(f"[{symbol}] 金叉过滤 | RSI={curr_rsi:.1f} < {rsi_long_min}，多头动能不足")
            return SIGNAL_HOLD

        # 3. 成交量：放量突破
        if curr_vol < curr_vol_ma * cfg["volume_confirm_ratio"]:
            logger.info(f"[{symbol}] 金叉过滤 | 量能不足（{curr_vol:.0f} < 均量×{cfg['volume_confirm_ratio']}）")
            return SIGNAL_HOLD

        # 4. MFI：极端低流动性过滤（非方向判断）
        if curr_mfi < mfi_long_min:
            logger.info(f"[{symbol}] 金叉过滤 | MFI={curr_mfi:.1f} < {mfi_long_min}，极低流动性异常")
            return SIGNAL_HOLD

        # 5. NFR：买盘不弱于卖盘
        if curr_flow_ratio < nfr_long:
            logger.info(f"[{symbol}] 金叉过滤 | NFR={curr_flow_ratio:.3f} < {nfr_long}，主动卖盘仍占优")
            return SIGNAL_HOLD

        logger.info(
            f"[{symbol}] 金叉 → LONG | ADX={curr_adx:.1f}  RSI={curr_rsi:.1f}  "
            f"MFI={curr_mfi:.1f}  NFR={curr_flow_ratio:.3f}"
        )
        return SIGNAL_LONG

    # ── 死叉：做空 ──────────────────────────────────────────
    if prev_short > prev_long and curr_short < curr_long:

        # 0. HTF 趋势方向：收盘价须在 HTF 均线下方（中期趋势向下才做空）
        if curr_close > htf_ema:
            logger.info(f"[{symbol}] 死叉过滤 | Close={curr_close:.4f} > {htf_desc}={htf_ema:.4f}，逆大趋势，拒绝做空")
            return SIGNAL_HOLD

        # 1. Regime：ADX 区间过滤（做空有独立上下限）
        if curr_adx < adx_short_min:
            logger.info(f"[{symbol}] 死叉过滤 | ADX={curr_adx:.1f} < {adx_short_min}，趋势强度不足做空")
            return SIGNAL_HOLD
        if curr_adx > adx_short_max:
            logger.info(f"[{symbol}] 死叉过滤 | ADX={curr_adx:.1f} > {adx_short_max}，极端波动，拒绝追空")
            return SIGNAL_HOLD

        # 2. RSI：动量方向（严进）
        if curr_rsi > rsi_short_max:
            logger.info(f"[{symbol}] 死叉过滤 | RSI={curr_rsi:.1f} > {rsi_short_max}，空头动能不足")
            return SIGNAL_HOLD

        # 3. 成交量：放量突破
        if curr_vol < curr_vol_ma * cfg["volume_confirm_ratio"]:
            logger.info(f"[{symbol}] 死叉过滤 | 量能不足（{curr_vol:.0f} < 均量×{cfg['volume_confirm_ratio']}）")
            return SIGNAL_HOLD

        # 4. MFI：过滤资金仍大量净流入（做空时机未到）
        if curr_mfi > mfi_short_max:
            logger.info(f"[{symbol}] 死叉过滤 | MFI={curr_mfi:.1f} > {mfi_short_max}，资金仍净流入，做空风险高")
            return SIGNAL_HOLD

        # 5. NFR：卖盘须明确占优
        if curr_flow_ratio > nfr_short:
            logger.info(f"[{symbol}] 死叉过滤 | NFR={curr_flow_ratio:.3f} > {nfr_short}，卖盘未占主导")
            return SIGNAL_HOLD

        logger.info(
            f"[{symbol}] 死叉 → SHORT | ADX={curr_adx:.1f}  RSI={curr_rsi:.1f}  "
            f"MFI={curr_mfi:.1f}  NFR={curr_flow_ratio:.3f}"
        )
        return SIGNAL_SHORT

    return SIGNAL_HOLD
