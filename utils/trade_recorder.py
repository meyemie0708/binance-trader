import csv
import os
from pathlib import Path
from datetime import datetime

RECORD_FILE = str(Path(__file__).parent.parent / "data" / "trades.csv")
_HEADERS = ["time", "symbol", "type", "action", "side", "quantity", "price", "tp", "sl", "note"]


def _ensure_file():
    os.makedirs(os.path.dirname(RECORD_FILE), exist_ok=True)
    if not os.path.exists(RECORD_FILE):
        with open(RECORD_FILE, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(_HEADERS)
        return
    # 旧文件缺少 type 列时自动补列头（迁移一次）
    with open(RECORD_FILE, "r", encoding="utf-8") as f:
        first = f.readline().strip()
    if first and "type" not in first.split(","):
        lines = Path(RECORD_FILE).read_text(encoding="utf-8").splitlines()
        lines[0] = ",".join(_HEADERS)
        Path(RECORD_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")


def record(symbol: str, action: str, side: str, quantity: float,
           price: float = 0.0, tp: float = 0.0, sl: float = 0.0,
           note: str = "", symbol_type: str = "signal"):
    _ensure_file()
    with open(RECORD_FILE, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow([
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            symbol, symbol_type, action, side, quantity, price, tp, sl, note,
        ])
