from client.binance_client import BinanceClient

_client: BinanceClient | None = None


def set_client(client: BinanceClient) -> None:
    global _client
    _client = client


def get_client() -> BinanceClient:
    global _client
    if _client is None:
        _client = BinanceClient()
    return _client
