from fastapi import APIRouter
from api.deps import get_client
from scanner.market_scanner import get_all_positions
from config import settings

router = APIRouter()


@router.get("/positions")
def positions():
    client = get_client()
    raw = get_all_positions(client)
    result = []
    for symbol, pos in raw.items():
        try:
            mark_price = client.get_mark_price(symbol)
        except Exception:
            mark_price = pos["entry_price"]

        entry = pos["entry_price"]
        # 标的物价格涨跌幅（未含杠杆）
        price_change_pct = 0.0
        if entry > 0:
            if pos["side"] == "LONG":
                price_change_pct = (mark_price - entry) / entry * 100
            else:
                price_change_pct = (entry - mark_price) / entry * 100

        # 保证金收益率 = 标的涨跌幅 × 杠杆倍数
        margin_return_pct = price_change_pct * settings.LEVERAGE

        result.append({
            "symbol":           symbol,
            "side":             pos["side"],
            "quantity":         pos["quantity"],
            "entry_price":      entry,
            "mark_price":       mark_price,
            "unrealized_pnl":   round(pos["unrealized_pnl"], 4),
            "price_change_pct": round(price_change_pct, 2),
            "pnl_pct":          round(margin_return_pct, 2),
            "leverage":         settings.LEVERAGE,
        })
    return result
