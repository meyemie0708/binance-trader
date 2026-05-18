from client.binance_client import BinanceClient
from utils.logger import logger


def check_position(client: BinanceClient, symbol: str) -> dict:
    """
    返回当前持仓状态。
    {
        "side": "LONG" | "SHORT" | "NONE",
        "quantity": float,
        "entry_price": float,
        "unrealized_pnl": float,
    }
    """
    pos = client.get_position(symbol)
    if pos["side"] != "NONE":
        logger.info(
            f"当前持仓 | {pos['side']}  qty={pos['quantity']}  "
            f"入场={pos['entry_price']:.2f}  浮盈={pos['unrealized_pnl']:.4f}U"
        )
    else:
        logger.info("当前无持仓")
    return pos
