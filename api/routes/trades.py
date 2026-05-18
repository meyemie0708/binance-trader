import csv
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, Query
from api.deps import get_client

router = APIRouter()

_CSV_PATH = Path(__file__).parent.parent.parent / "data" / "trades.csv"
_MATCH_WINDOW_SEC = 60


def _load_csv_annotations(start_ts: float) -> list[dict]:
    """读取 CSV 中今日开仓条目，供匹配注入 note 和 type。"""
    result = []
    if not _CSV_PATH.exists():
        return result
    with open(_CSV_PATH, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                ts = datetime.strptime(row["time"], "%Y-%m-%d %H:%M:%S").timestamp()
            except ValueError:
                continue
            if ts < start_ts:
                continue
            result.append({
                "symbol":  row["symbol"],
                "action":  row["action"],
                "side":    row["side"],
                "ts":      ts,
                "note":    row.get("note", ""),
                "type":    row.get("type", "signal"),
                "matched": False,
            })
    return result


def _find_annotation(annotations: list[dict], symbol: str, action: str, side: str, ts: float) -> dict:
    """找最近未匹配的 CSV 条目（60s 内），返回 note 和 type。"""
    best = None
    for ann in annotations:
        if ann["matched"]:
            continue
        if ann["symbol"] != symbol or ann["action"] != action or ann["side"] != side:
            continue
        diff = abs(ann["ts"] - ts)
        if diff > _MATCH_WINDOW_SEC:
            continue
        if best is None or diff < abs(best["ts"] - ts):
            best = ann
    if best:
        best["matched"] = True
        return {"note": best["note"], "type": best["type"]}
    return {"note": "", "type": "signal"}


@router.get("/trades")
def trades(limit: int = Query(100, ge=1, le=1000)):
    client = get_client()

    today_local = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    start_ms = int(today_local.timestamp() * 1000)
    start_ts = today_local.timestamp()

    all_raw = []
    from_id = None
    while True:
        if from_id is None:
            batch = client._client.futures_account_trades(startTime=start_ms, limit=1000)
        else:
            batch = client._client.futures_account_trades(fromId=from_id, limit=1000)
        all_raw.extend(batch)
        if len(batch) < 1000:
            break
        from_id = batch[-1]["id"] + 1

    annotations = _load_csv_annotations(start_ts)

    result = []
    for t in reversed(all_raw):
        pnl = float(t["realizedPnl"])
        is_open = pnl == 0.0
        side_raw = t["side"]
        action = "open" if is_open else "close"
        direction = ("LONG" if side_raw == "BUY" else "SHORT") if is_open else ("LONG" if side_raw == "SELL" else "SHORT")
        trade_ts = t["time"] / 1000

        ann = _find_annotation(annotations, t["symbol"], action, direction, trade_ts)

        result.append({
            "time":         datetime.fromtimestamp(trade_ts).strftime("%Y-%m-%d %H:%M:%S"),
            "symbol":       t["symbol"],
            "type":         ann["type"],
            "action":       action,
            "side":         direction,
            "quantity":     t["qty"],
            "price":        t["price"],
            "realized_pnl": round(pnl, 4) if not is_open else None,
            "commission":   round(float(t["commission"]), 4),
            "note":         ann["note"],
        })

    return result[:limit]
