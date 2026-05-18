from concurrent.futures import ThreadPoolExecutor, wait

from config import settings
from strategy.bb_ma_strategy import (
    get_signal, SIGNAL_HOLD,
    _ma_convergence_direction, _detect_macd_divergence,
    _bb_position, _bb_expanding,
)
from utils.logger import logger


def get_qualified_symbols(client) -> tuple[list[str], list[dict]]:
    """
    一次 API 调用拉取全市场 24h ticker，按成交量过滤并排序。
    返回 (符合条件的 symbol 列表, 原始 tickers)，tickers 供突破扫描复用。
    """
    tickers = client._client.futures_ticker()
    qualified = [
        t for t in tickers
        if t["symbol"].endswith("USDT")
        and t["symbol"] not in settings.SYMBOL_BLACKLIST
        and float(t["quoteVolume"]) >= settings.MIN_24H_VOLUME_USDT
    ]
    qualified.sort(key=lambda t: float(t["quoteVolume"]), reverse=True)
    symbols = [t["symbol"] for t in qualified]
    logger.info(f"扫描器 | 符合量能条件品种数: {len(symbols)}  门槛: {settings.MIN_24H_VOLUME_USDT/1e8:.0f}亿U")
    return symbols, tickers


def _check_spike(client, symbol: str, price_change_pct: float) -> dict | None:
    """
    突破品种细筛：量能倍数 + NFR 方向过滤。
    返回含完整指标的 dict，或 None（不符合条件）。
    """
    df = client.get_klines(symbol, "15m", 30)
    vol_ma = df["volume"].rolling(settings.VOLUME_MA_PERIOD).mean().iloc[-2]
    ratio  = float(df["volume"].iloc[-2]) / float(vol_ma) if vol_ma > 0 else 0.0
    if ratio < settings.BREAKOUT_VOLUME_SPIKE_RATIO:
        logger.debug(f"[breakout] {symbol} 量能倍数不足 {ratio:.1f}x < {settings.BREAKOUT_VOLUME_SPIKE_RATIO}x")
        return None

    nfr = float(
        (df["taker_buy_base"] / df["volume"].replace(0, float("nan")))
        .rolling(settings.NET_FLOW_PERIOD).mean().iloc[-2]
    )
    if nfr >= settings.BREAKOUT_NFR_LONG_MIN:
        direction = "LONG"
    elif nfr <= settings.BREAKOUT_NFR_SHORT_MAX:
        direction = "SHORT"
    else:
        logger.debug(f"[breakout] {symbol} NFR={nfr:.3f} 方向不明，过滤")
        return None

    return {
        "symbol":           symbol,
        "direction":        direction,
        "spike_ratio":      round(ratio, 1),
        "nfr":              round(nfr, 3),
        "price_change_pct": round(price_change_pct, 2),
    }


def get_breakout_symbols(client, tickers: list[dict]) -> list[dict]:
    """
    从已有 ticker 中检测量能突破品种（未达主门槛但资金异动显著）。
    两阶段：ticker 粗筛 → K 线细筛（量能倍数 + NFR）。
    返回 list[dict]，每项含 symbol/direction/spike_ratio/nfr/price_change_pct。
    """
    candidates = [
        (t["symbol"], float(t["priceChangePercent"])) for t in tickers
        if t["symbol"].endswith("USDT")
        and t["symbol"] not in settings.SYMBOL_BLACKLIST
        and settings.BREAKOUT_MIN_VOLUME <= float(t["quoteVolume"]) < settings.MIN_24H_VOLUME_USDT
        and abs(float(t["priceChangePercent"])) >= settings.BREAKOUT_PRICE_CHANGE_PCT
    ]
    if not candidates:
        logger.info("突破品种 | 粗筛无候选")
        return []

    logger.info(f"突破品种 | 粗筛候选 {len(candidates)} 个，开始细筛")
    results: list[dict] = []
    executor = ThreadPoolExecutor(max_workers=10)
    futures  = {executor.submit(_check_spike, client, s, pct): s for s, pct in candidates}
    try:
        done, not_done = wait(futures, timeout=settings.SCAN_TASK_TIMEOUT_SEC)
        for f in done:
            try:
                item = f.result()
                if item is not None:
                    results.append(item)
            except Exception as e:
                logger.warning(f"[breakout] {futures[f]} 量能检测失败: {e}")
        for f in not_done:
            f.cancel()
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    results.sort(key=lambda x: x["spike_ratio"], reverse=True)
    results = results[:settings.BREAKOUT_MAX_SYMBOLS]
    if results:
        details = ", ".join(
            f"{r['symbol']}({r['spike_ratio']}x {r['direction']} NFR={r['nfr']:.2f})"
            for r in results
        )
        logger.info(f"突破品种 | 发现 {len(results)} 个: {details}")
    return results


def _fetch_signal(client, symbol: str) -> tuple[str, str]:
    """
    拉取单个 symbol 的多周期 K 线并计算信号，供并发调用。
    新策略使用 日线+4h+1h+30m 四条 K 线，同时注入资金费率。
    """
    cfg = {"symbol": symbol, "funding_rate": 0.0}
    try:
        cfg["funding_rate"] = client.get_funding_rate(symbol)
    except Exception:
        pass
    signal = get_signal(client, symbol, cfg)
    return symbol, signal


def scan_signals(client, symbols: list[str], max_workers: int = 8) -> dict[str, str]:
    """
    并发拉取所有 symbol 的多周期 K 线，计算信号。
    新策略每币种需拉取 4 条 K 线，并发数从 20 → 8 防止 Binance 限速。
    返回 {symbol: "LONG"/"SHORT"/"HOLD"}
    """
    results  = {}
    executor = ThreadPoolExecutor(max_workers=max_workers)
    futures  = {executor.submit(_fetch_signal, client, s): s for s in symbols}
    try:
        done, not_done = wait(futures, timeout=settings.SCAN_TASK_TIMEOUT_SEC)
        for future in done:
            sym = futures[future]
            try:
                symbol, signal = future.result()
                results[symbol] = signal
            except Exception as e:
                logger.warning(f"[{sym}] 信号计算失败，跳过: {e}")
                results[sym] = SIGNAL_HOLD
        for future in not_done:
            sym = futures[future]
            future.cancel()
            logger.warning(f"[{sym}] 信号计算超过 {settings.SCAN_TASK_TIMEOUT_SEC}s，跳过")
            results[sym] = SIGNAL_HOLD
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    return results


def get_all_positions(client) -> dict[str, dict]:
    """
    一次 API 调用拉取所有持仓，返回 {symbol: pos_info}。
    只返回有实际持仓（positionAmt != 0）的品种。
    """
    raw       = client._client.futures_position_information()
    positions = {}
    for p in raw:
        amt = float(p["positionAmt"])
        if amt == 0:
            continue
        positions[p["symbol"]] = {
            "side":           "LONG" if amt > 0 else "SHORT",
            "quantity":       abs(amt),
            "entry_price":    float(p["entryPrice"]),
            "unrealized_pnl": float(p["unRealizedProfit"]),
            "open_time_ms":   int(p.get("updateTime") or 0),  # 仓位最近更新时间（毫秒）
        }
    return positions


def fetch_signal_detail(client, symbol: str) -> dict:
    """
    拉取多周期 K 线并计算信号 + 指标详情，供 API 展示用。
    与 get_signal() 保持相同的懒加载策略：先 day+4h，有信号再拉小周期。
    """
    from strategy.bb_ma_strategy import (
        SIGNAL_LONG, SIGNAL_SHORT, SIGNAL_HOLD as _HOLD,
        _get_super_trend_cached,
        _get_daily_bias,
        _get_4h_signal,
        _check_breakout_ma60,
        _confirm_entry,
        _bb_rainbow,
        _check_crash_warning,
    )

    funding_rate = 0.0
    try:
        funding_rate = client.get_funding_rate(symbol)
    except Exception:
        pass

    try:
        df_day = client.get_klines(symbol, "1d", settings.DAILY_KLINE_LIMIT)
        df_4h  = client.get_klines(symbol, "4h", settings.H4_KLINE_LIMIT)
    except Exception as e:
        logger.warning(f"[{symbol}] fetch_signal_detail K 线获取失败: {e}")
        return {"symbol": symbol, "signal": SIGNAL_HOLD}

    super_trend = _get_super_trend_cached(client, symbol)
    daily_bias  = _get_daily_bias(df_day)
    signal_4h   = _get_4h_signal(df_4h, daily_bias, super_trend)
    if signal_4h == _HOLD:
        signal_4h = _check_breakout_ma60(df_4h)

    bb_pos    = _bb_position(df_4h, float(df_4h["close"].iloc[-2]))
    ma_dir_4h = _ma_convergence_direction(df_4h)
    div_4h    = _detect_macd_divergence(df_4h)
    bb_exp    = _bb_expanding(df_4h)

    # 小周期指标（懒加载，无信号时跳过）
    ma_dir_1h = ma_dir_30m = ma_dir_15m = "N/A"
    df_1h = df_30m = df_15m = None
    if signal_4h != _HOLD:
        try:
            df_1h  = client.get_klines(symbol, "1h",  settings.H1_KLINE_LIMIT)
            df_30m = client.get_klines(symbol, "30m", settings.M30_KLINE_LIMIT)
            df_15m = client.get_klines(symbol, "15m", settings.M15_KLINE_LIMIT)
            ma_dir_1h  = _ma_convergence_direction(df_1h)
            ma_dir_30m = _ma_convergence_direction(df_30m)
            ma_dir_15m = _ma_convergence_direction(df_15m)
        except Exception as e:
            logger.warning(f"[{symbol}] 小周期 K 线获取失败: {e}")

    # 最终信号（复用已拉取 K 线，与 get_signal() 逻辑一致）
    signal = _HOLD
    if signal_4h != _HOLD:
        # 安全过滤
        if signal_4h == SIGNAL_LONG and _bb_rainbow(df_4h):
            pass
        elif signal_4h == SIGNAL_LONG and _check_crash_warning(df_4h):
            pass
        elif signal_4h == SIGNAL_LONG and funding_rate > settings.FUNDING_LONG_MAX:
            pass
        elif signal_4h == SIGNAL_SHORT and funding_rate < settings.FUNDING_SHORT_MIN:
            pass
        elif _confirm_entry(df_1h, df_30m, signal_4h, df_15m):
            signal = signal_4h

    return {
        "symbol":       symbol,
        "signal":       signal,
        "super_trend":  super_trend,
        "daily_bias":   daily_bias,
        "signal_4h":    signal_4h,
        "bb_position":  bb_pos,
        "ma_dir_4h":    ma_dir_4h,
        "ma_dir_1h":    ma_dir_1h,
        "ma_dir_30m":   ma_dir_30m,
        "ma_dir_15m":   ma_dir_15m,
        "macd_div_4h":  div_4h,
        "bb_expanding": bb_exp,
        "funding_rate": round(funding_rate * 100, 4),
    }


def scan_signals_detail(client, symbols: list[str], max_workers: int = 8) -> list[dict]:
    """并发扫描，返回含详细指标的信号列表（仅 LONG/SHORT）。"""
    results  = []
    executor = ThreadPoolExecutor(max_workers=max_workers)
    futures  = {executor.submit(fetch_signal_detail, client, s): s for s in symbols}
    try:
        done, not_done = wait(futures, timeout=settings.SCAN_TASK_TIMEOUT_SEC)
        for future in done:
            sym = futures[future]
            try:
                detail = future.result()
                if detail.get("signal") != SIGNAL_HOLD:
                    results.append(detail)
            except Exception as e:
                logger.warning(f"[{sym}] 详细信号计算失败，跳过: {e}")
        for future in not_done:
            sym = futures[future]
            future.cancel()
            logger.warning(f"[{sym}] 详细信号计算超过 {settings.SCAN_TASK_TIMEOUT_SEC}s，跳过")
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    results.sort(key=lambda x: x.get("signal", ""))
    return results
