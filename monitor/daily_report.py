from datetime import datetime, timedelta
from utils.logger import logger

_last_report_date: str | None = None


def check_daily_report(client) -> None:
    """
    每天 09:00 发送日报（在主循环每轮调用，命中时间窗口后发送且当天只发一次）。
    内容：当前本金、昨日收益额/收益率、累计收益额。
    """
    global _last_report_date

    now = datetime.now()
    if now.hour != 9:
        return

    today_str = now.strftime("%Y-%m-%d")
    if _last_report_date == today_str:
        return

    _last_report_date = today_str

    try:
        from utils.notifier import send_daily_report
        from api.state import trader_state

        acc = client.get_account_summary()
        wallet = acc["wallet_balance"]

        # 昨日 00:00 → 今日 00:00（本地时间）
        today_midnight   = now.replace(hour=0, minute=0, second=0, microsecond=0)
        yesterday_start  = today_midnight - timedelta(days=1)
        yesterday_pnl    = client.get_realized_pnl(
            start_ms=int(yesterday_start.timestamp() * 1000),
            end_ms=int(today_midnight.timestamp() * 1000),
        )
        yesterday_pct = (yesterday_pnl / wallet * 100) if wallet > 0 else 0.0

        # 累计收益：从服务启动时起（无记录则取昨日 00:00）
        started_at = trader_state.started_at
        start_ms   = int(started_at.timestamp() * 1000) if started_at else \
                     int(yesterday_start.timestamp() * 1000)
        total_pnl  = client.get_realized_pnl(start_ms=start_ms)

        send_daily_report(wallet, yesterday_pnl, yesterday_pct, total_pnl)
        logger.info(f"[daily_report] 日报已发送 | 昨日={yesterday_pnl:+.2f}U 累计={total_pnl:+.2f}U")

    except Exception as e:
        logger.error(f"[daily_report] 发送失败: {e}")
