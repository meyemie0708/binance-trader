import math
import time
import pandas as pd
from binance.client import Client
from binance.exceptions import BinanceAPIException
from config import settings
from utils.logger import logger


class BinanceClient:
    def __init__(self):
        self._client = Client(
            api_key=settings.API_KEY,
            api_secret=settings.API_SECRET,
            requests_params={"timeout": settings.BINANCE_REQUEST_TIMEOUT},
        )
        if settings.TESTNET:
            self._client.FUTURES_URL = "https://testnet.binancefuture.com/fapi"
            logger.info("使用测试网环境")
        else:
            logger.info("使用真实交易环境")
        self._symbol_info_cache: dict = {}

    def get_klines(self, symbol: str, interval: str, limit: int = 100) -> pd.DataFrame:
        last_exc = None
        for attempt in range(3):
            try:
                raw = self._client.futures_klines(symbol=symbol, interval=interval, limit=limit)
                df = pd.DataFrame(raw, columns=[
                    "open_time", "open", "high", "low", "close", "volume",
                    "close_time", "quote_volume", "trades",
                    "taker_buy_base", "taker_buy_quote", "ignore",
                ])
                for col in ("open", "high", "low", "close", "volume", "taker_buy_base"):
                    df[col] = df[col].astype(float)
                return df
            except Exception as e:
                last_exc = e
                if attempt < 2:
                    time.sleep(2 ** attempt)  # 1s, 2s 退避
        raise last_exc

    def get_usdt_balance(self) -> float:
        balances = self._client.futures_account_balance()
        for b in balances:
            if b["asset"] == "USDT":
                return float(b["availableBalance"])
        return 0.0

    def get_account_summary(self) -> dict:
        """返回账户总览：总资产（本金）、可用余额、保证金占用、浮动盈亏。"""
        acc = self._client.futures_account()
        return {
            "wallet_balance":     float(acc["totalWalletBalance"]),
            "available_balance":  float(acc["availableBalance"]),
            "initial_margin":     float(acc["totalInitialMargin"]),
            "unrealized_profit":  float(acc["totalUnrealizedProfit"]),
            "margin_balance":     float(acc["totalMarginBalance"]),
        }

    def get_mark_price(self, symbol: str) -> float:
        data = self._client.futures_mark_price(symbol=symbol)
        return float(data["markPrice"])

    def get_funding_rate(self, symbol: str) -> float:
        data = self._client.futures_mark_price(symbol=symbol)
        if isinstance(data, list):
            data = data[0] if data else {}
        return float(data.get("lastFundingRate", 0.0))

    def get_position(self, symbol: str) -> dict:
        positions = self._client.futures_position_information(symbol=symbol)
        for p in positions:
            if p["symbol"] == symbol:
                amt = float(p["positionAmt"])
                return {
                    "side": "LONG" if amt > 0 else ("SHORT" if amt < 0 else "NONE"),
                    "quantity": abs(amt),
                    "entry_price": float(p["entryPrice"]),
                    "unrealized_pnl": float(p["unRealizedProfit"]),
                }
        return {"side": "NONE", "quantity": 0.0, "entry_price": 0.0, "unrealized_pnl": 0.0}

    def is_hedge_mode(self) -> bool:
        config = self._client.futures_get_position_mode()
        return config.get("dualSidePosition", False)

    def get_min_notional(self, symbol: str) -> float:
        info = self.get_symbol_info(symbol)
        for f in info.get("filters", []):
            if f["filterType"] == "MIN_NOTIONAL":
                return float(f["notional"])
        return 5.0

    def set_leverage(self, symbol: str, leverage: int):
        try:
            self._client.futures_change_leverage(symbol=symbol, leverage=leverage)
            logger.info(f"杠杆已设置为 {leverage}x  [{symbol}]")
        except BinanceAPIException as e:
            logger.warning(f"设置杠杆失败: {e.message}")

    def place_market_order(self, symbol: str, side: str, quantity: float) -> dict:
        resp = self._client.futures_create_order(
            symbol=symbol,
            side=side,
            type="MARKET",
            quantity=quantity,
            newOrderRespType="RESULT",
        )
        logger.info(f"市价单成交 | {side} {quantity} {symbol} | orderId={resp['orderId']}")
        return resp

    def _round_to_tick(self, price: float, symbol: str) -> float:
        info = self.get_symbol_info(symbol)
        tick_size = 0.1
        for f in info.get("filters", []):
            if f["filterType"] == "PRICE_FILTER":
                tick_size = float(f["tickSize"])
                break
        precision = max(0, round(-math.log10(tick_size)))
        return round(round(price / tick_size) * tick_size, precision)

    def place_stop_order(self, symbol: str, side: str, stop_price: float,
                         order_type: str, quantity: float) -> dict:
        price = self._round_to_tick(stop_price, symbol)
        # 2025-12-09 后条件单路由到 algo 接口，返回 algoId 而非 orderId
        resp = self._client.futures_create_order(
            symbol=symbol,
            side=side,
            type=order_type,
            stopPrice=str(price),
            quantity=quantity,
            reduceOnly=True,
        )
        order_id = resp.get("algoId") or resp.get("orderId", "N/A")
        logger.info(f"{order_type} 挂单 | {side} stopPrice={price} quantity={quantity} | id={order_id}")
        return resp

    def place_trailing_stop(self, symbol: str, side: str, quantity: float,
                            callback_rate: float, activation_price: float | None = None) -> dict:
        """
        挂追踪止损单（TRAILING_STOP_MARKET）。
        callback_rate: 回调比例，单位 %（如 1.5 表示从最高点回撤 1.5% 触发）。
        activation_price: 激活价格，达到此价格后才开始追踪（None = 立即追踪）。
        """
        params = dict(
            symbol=symbol,
            side=side,
            type="TRAILING_STOP_MARKET",
            quantity=quantity,
            callbackRate=callback_rate,
            reduceOnly=True,
        )
        if activation_price is not None:
            params["activatePrice"] = str(self._round_to_tick(activation_price, symbol))
        resp = self._client.futures_create_order(**params)
        order_id = resp.get("algoId") or resp.get("orderId", "N/A")
        act_str = f" activatePrice={params.get('activatePrice', 'immediate')}"
        logger.info(
            f"TRAILING_STOP 挂单 | {side} callbackRate={callback_rate}%"
            f"{act_str} quantity={quantity} | id={order_id}"
        )
        return resp

    def cancel_order(self, symbol: str, order_id: int, is_algo: bool = False):
        if is_algo:
            self._client.futures_cancel_algo_order(symbol=symbol, algoId=order_id)
        else:
            self._client.futures_cancel_order(symbol=symbol, orderId=order_id)
        logger.info(f"已撤单 | {'algo' if is_algo else 'order'} id={order_id} [{symbol}]")

    def cancel_all_orders(self, symbol: str):
        # 普通挂单 + algo 条件单都要撤
        try:
            self._client.futures_cancel_all_open_orders(symbol=symbol)
        except BinanceAPIException as e:
            logger.warning(f"撤普通挂单失败: {e.message}")
        try:
            self._client.futures_cancel_all_algo_open_orders(symbol=symbol)
        except BinanceAPIException as e:
            logger.warning(f"撤 algo 挂单失败: {e.message}")
        logger.info(f"已撤销 {symbol} 所有挂单（含条件单）")

    def get_realized_pnl(self, start_ms: int | None = None, end_ms: int | None = None, days: int = 2) -> float:
        """
        拉取已实现盈亏（来自交易所 REALIZED_PNL 流水，含 TP/SL 触发）。
        start_ms: 起始毫秒时间戳；不传则取 days 天前的 00:00:00 UTC。
        end_ms:   结束毫秒时间戳；不传则取当前。
        """
        if start_ms is None:
            from datetime import datetime, timezone, timedelta
            today_utc = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            since = today_utc - timedelta(days=days - 1)
            start_ms = int(since.timestamp() * 1000)
        kwargs = dict(incomeType="REALIZED_PNL", startTime=start_ms, limit=1000)
        if end_ms is not None:
            kwargs["endTime"] = end_ms
        records = self._client.futures_income_history(**kwargs)
        return sum(float(r["income"]) for r in records)

    def get_open_orders(self, symbol: str) -> list[dict]:
        """
        查询 symbol 的所有当前挂单（普通订单 + algo 条件单合并返回）。
        2025-12 后 STOP_MARKET 走 algo 接口，两路都查以确保不遗漏。
        """
        orders: list[dict] = []
        try:
            orders.extend(self._client.futures_get_open_orders(symbol=symbol))
        except BinanceAPIException as e:
            logger.warning(f"[{symbol}] 查询普通挂单失败: {e.message}")
        try:
            raw = self._client.futures_get_open_algo_orders()
            # API 返回 {"orders": [...], "total": N}
            algo_all = raw.get("orders", raw) if isinstance(raw, dict) else raw
            orders.extend([o for o in algo_all if o.get("symbol") == symbol])
        except BinanceAPIException as e:
            logger.warning(f"[{symbol}] 查询 algo 挂单失败: {e.message}")
        except Exception as e:
            logger.warning(f"[{symbol}] 查询 algo 挂单异常: {e}")
        return orders

    def get_symbol_info(self, symbol: str) -> dict:
        if symbol not in self._symbol_info_cache:
            info = self._client.futures_exchange_info()
            for s in info["symbols"]:
                self._symbol_info_cache[s["symbol"]] = s
            logger.info(f"交易对信息已缓存（共 {len(self._symbol_info_cache)} 个）")
        return self._symbol_info_cache.get(symbol, {})
