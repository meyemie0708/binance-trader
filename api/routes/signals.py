import time
from fastapi import APIRouter
from api.deps import get_client
from scanner.market_scanner import get_qualified_symbols, scan_signals_detail

router = APIRouter()

_cache: dict = {"data": None, "ts": 0}
_TTL = 60  # 秒


@router.get("/signals")
def signals():
    now = time.time()
    if _cache["data"] is not None and now - _cache["ts"] < _TTL:
        return {"cached": True, "data": _cache["data"]}

    client = get_client()
    symbols, tickers = get_qualified_symbols(client)
    # 只取前 100 个品种（按成交量降序），避免全量扫描超时
    result = scan_signals_detail(client, symbols[:100])

    _cache["data"] = result
    _cache["ts"] = now
    return {"cached": False, "data": result}
