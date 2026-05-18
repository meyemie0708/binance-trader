from fastapi import APIRouter, Depends, HTTPException, Query
from api.deps import get_client
from api.security import require_api_token
from scanner.market_scanner import get_all_positions
from utils.logger import logger
from utils.trade_lock import TRADE_LOCK

router = APIRouter()

_SL_TP_TYPES = {"STOP_MARKET", "STOP", "TAKE_PROFIT_MARKET", "TRAILING_STOP_MARKET"}


def _normalize_order(symbol: str, o: dict) -> dict | None:
    order_type = o.get("type") or o.get("orderType") or ""
    if order_type not in _SL_TP_TYPES:
        return None

    is_algo  = "algoId" in o
    order_id = o.get("algoId") if is_algo else o.get("orderId")

    # algo 订单用 triggerPrice；TRAILING_STOP_MARKET 的激活价在 activatePrice
    if order_type == "TRAILING_STOP_MARKET":
        stop_price = float(o.get("activatePrice") or o.get("activationPrice") or 0)
    else:
        stop_price = float(o.get("triggerPrice") or o.get("stopPrice") or 0)

    callback_rate = o.get("callbackRate")

    type_label = {
        "STOP_MARKET":          "止损",
        "STOP":                 "止损限价",
        "TAKE_PROFIT_MARKET":   "止盈",
        "TRAILING_STOP_MARKET": "追踪止盈",
    }.get(order_type, order_type)

    return {
        "symbol":        symbol,
        "order_id":      order_id,
        "is_algo":       is_algo,
        "type":          order_type,
        "type_label":    type_label,
        "side":          o.get("side", ""),
        "stop_price":    stop_price,
        "quantity":      float(o.get("qty") or o.get("quantity") or o.get("origQty") or 0),
        "callback_rate": float(callback_rate) if callback_rate else None,
    }


@router.get("/orders")
def get_orders():
    client = get_client()
    positions = get_all_positions(client)

    # 先收集所有挂单
    all_items: list[dict] = []
    for symbol in positions:
        try:
            orders = client.get_open_orders(symbol)
        except Exception as e:
            logger.warning(f"[{symbol}] 查询挂单失败: {e}")
            continue
        for o in orders:
            item = _normalize_order(symbol, o)
            if item:
                all_items.append(item)

    # 同品种+类型+方向只保留 order_id 最大的一条（最新），去除重复止损单
    seen: dict[tuple, dict] = {}
    for item in all_items:
        key = (item["symbol"], item["type"], item["side"])
        if key not in seen or item["order_id"] > seen[key]["order_id"]:
            seen[key] = item

    return list(seen.values())


@router.delete("/orders/{order_id}", dependencies=[Depends(require_api_token)])
def cancel_order(
    order_id: int,
    symbol: str = Query(...),
    is_algo: bool = Query(False),
):
    client = get_client()
    try:
        with TRADE_LOCK:
            client.cancel_order(symbol.upper(), order_id, is_algo)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "order_id": order_id, "symbol": symbol.upper()}
