from fastapi import APIRouter, Depends, HTTPException
from api.deps import get_client
from api.security import require_api_token
from scanner.market_scanner import get_all_positions
from order.order_manager import close_position
from utils.trade_lock import TRADE_LOCK

router = APIRouter()


@router.post("/positions/{symbol}/close", dependencies=[Depends(require_api_token)])
def close(symbol: str):
    client = get_client()
    with TRADE_LOCK:
        positions = get_all_positions(client)
        pos = positions.get(symbol.upper())
        if not pos:
            raise HTTPException(status_code=404, detail=f"{symbol} 无持仓")
        ok = close_position(client, symbol.upper(), pos["side"], pos["quantity"])
    if not ok:
        raise HTTPException(status_code=500, detail=f"{symbol} 平仓失败，请查看日志并手动确认")
    return {"ok": True, "symbol": symbol.upper(), "side": pos["side"], "quantity": pos["quantity"]}
