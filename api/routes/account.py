from datetime import datetime
from fastapi import APIRouter
from api.deps import get_client
from api.state import trader_state
from scanner.market_scanner import get_all_positions
from config import settings

router = APIRouter()


@router.get("/account")
def account():
    client = get_client()
    summary   = client.get_account_summary()
    positions = get_all_positions(client)

    wallet   = summary["wallet_balance"]
    balance  = summary["available_balance"]

    # 未实现收益
    total_unrealized = sum(p["unrealized_pnl"] for p in positions.values())
    total_margin = sum(
        p["entry_price"] * p["quantity"] / settings.LEVERAGE
        for p in positions.values()
        if p["entry_price"] > 0
    )
    unrealized_pct = (total_unrealized / total_margin * 100) if total_margin > 0 else 0.0

    # 已实现收益：从服务启动时刻起，无记录则回退到今日 00:00
    started_at = trader_state.started_at
    if started_at:
        start_ms      = int(started_at.timestamp() * 1000)
        started_at_str = started_at.strftime("%m-%d %H:%M")
    else:
        start_ms      = None
        started_at_str = None
    realized_pnl = client.get_realized_pnl(start_ms=start_ms)
    realized_pct = (realized_pnl / wallet * 100) if wallet > 0 else 0.0

    # 当日已实现收益（今日本地时间 00:00 起）
    today_ms = int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)
    today_realized_pnl = client.get_realized_pnl(start_ms=today_ms)
    today_realized_pct = (today_realized_pnl / wallet * 100) if wallet > 0 else 0.0

    return {
        "wallet_balance":   round(wallet, 2),
        "balance":          round(balance, 2),
        "position_count":   len(positions),
        "max_positions":    settings.MAX_POSITIONS,
        "testnet":          settings.TESTNET,
        "unrealized_pnl":   round(total_unrealized, 2),
        "unrealized_pct":   round(unrealized_pct, 2),
        "total_margin":     round(total_margin, 2),
        "realized_pnl":       round(realized_pnl, 2),
        "realized_pct":       round(realized_pct, 2),
        "started_at":         started_at_str,
        "today_realized_pnl": round(today_realized_pnl, 2),
        "today_realized_pct": round(today_realized_pct, 2),
    }
