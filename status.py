"""
运行方式：.venv/bin/python status.py
实时查看所有持仓、余额、当前信号、近期交易记录
"""
import csv
from pathlib import Path
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

from client.binance_client import BinanceClient
from scanner.market_scanner import get_all_positions, _build_cfg
from strategy.ma_crossover import get_signal, _calc_rsi
from config import settings


SEP  = "─" * 56
SEP2 = "═" * 56


def _c(text, code): return f"\033[{code}m{text}\033[0m"
def green(t):  return _c(t, "32")
def red(t):    return _c(t, "31")
def yellow(t): return _c(t, "33")
def bold(t):   return _c(t, "1")
def cyan(t):   return _c(t, "36")


def _fetch_symbol(client: BinanceClient, symbol: str) -> dict:
    cfg   = _build_cfg(symbol)
    price = client.get_mark_price(symbol)
    df    = client.get_klines(symbol, cfg["kline_interval"], cfg["kline_limit"])
    df["ma_short"] = df["close"].rolling(cfg["ma_short"]).mean()
    df["ma_long"]  = df["close"].rolling(cfg["ma_long"]).mean()
    rsi_s  = _calc_rsi(df["close"], cfg["rsi_period"])
    curr   = df.iloc[-2]
    signal = get_signal(df, cfg)
    return {
        "symbol":   symbol,
        "price":    price,
        "ma_short": curr["ma_short"],
        "ma_long":  curr["ma_long"],
        "rsi":      rsi_s.iloc[-2],
        "signal":   signal,
        "cfg":      cfg,
    }


def show_status():
    client   = BinanceClient()
    balance  = client.get_usdt_balance()
    positions = get_all_positions(client)

    print()
    print(bold(SEP2))
    print(bold(f"  全市场扫描状态  [{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]"))
    print(bold(f"  可用余额: {green(f'{balance:.2f} USDT')}  持仓数: {len(positions)}/{settings.MAX_POSITIONS}"))
    print(bold(SEP2))

    if not positions:
        print(f"\n  {yellow('当前无持仓')}\n")
    else:
        symbols = list(positions.keys())
        results = {}
        with ThreadPoolExecutor(max_workers=len(symbols)) as ex:
            futures = {ex.submit(_fetch_symbol, client, s): s for s in symbols}
            for f in as_completed(futures):
                sym = futures[f]
                try:
                    results[sym] = f.result()
                except Exception as e:
                    results[sym] = {"symbol": sym, "error": str(e)}

        for symbol in symbols:
            pos  = positions[symbol]
            data = results.get(symbol, {})

            print()
            if "error" in data:
                print(f"  {bold(symbol)}  {red('获取失败: ' + data['error'])}")
                print(SEP)
                continue

            cfg    = data["cfg"]
            signal = data["signal"]
            signal_str = {
                "LONG":  green("LONG  ▲ 金叉"),
                "SHORT": red("SHORT ▼ 死叉"),
                "HOLD":  yellow("HOLD  — 观望"),
            }.get(signal, signal)

            print(f"  {bold(cyan(symbol))}    标记价: {data['price']:.2f} USDT")
            print(SEP)

            side_str = green("多单 LONG") if pos["side"] == "LONG" else red("空单 SHORT")
            pnl      = pos["unrealized_pnl"]
            pnl_str  = green(f"+{pnl:.4f} U") if pnl >= 0 else red(f"{pnl:.4f} U")
            print(f"  持仓方向    {side_str}")
            print(f"  持仓数量    {pos['quantity']}")
            print(f"  开仓均价    {pos['entry_price']:.2f} USDT")
            print(f"  浮动盈亏    {pnl_str}")
            print(f"  当前信号    {signal_str}")
            print(f"  MA{cfg['ma_short']}/{cfg['ma_long']}        {data['ma_short']:.2f} / {data['ma_long']:.2f}")
            print(f"  RSI({cfg['rsi_period']})      {data['rsi']:.1f}")

    # 近期交易记录
    print()
    print(SEP)
    record_file = Path(__file__).parent / "data" / "trades.csv"
    if record_file.exists():
        with open(record_file, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        recent = rows[-8:] if len(rows) >= 8 else rows
        if recent:
            print(f"  近期交易记录（最近 {len(recent)} 条）")
            print(f"  {'时间':<20} {'品种':<12} {'操作':<6} {'方向':<14} {'数量':<10} {'价格'}")
            for r in reversed(recent):
                op    = green("开仓") if r["action"] == "open" else red("平仓")
                side  = green(r["side"]) if r["side"] == "LONG" else red(r["side"])
                price = f"{float(r['price']):.2f}" if r.get("price") and float(r["price"]) > 0 else "-"
                print(f"  {r['time']:<20} {r['symbol']:<12} {op}   {side:<22} {r['quantity']:<10} {price}")
        else:
            print(f"  {yellow('暂无交易记录')}")
    else:
        print(f"  {yellow('暂无交易记录')}")

    print(SEP)
    print()


if __name__ == "__main__":
    show_status()
