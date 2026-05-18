import os
from dotenv import load_dotenv

load_dotenv()

# --- API 凭证（从 .env 文件读取，勿硬编码）---
API_KEY    = os.getenv("BINANCE_API_KEY", "")
API_SECRET = os.getenv("BINANCE_API_SECRET", "")
TESTNET    = os.getenv("TESTNET", "True").lower() == "true"

# ─────────────────────────────────────────────────────────
# API 服务配置
# 默认仅监听本机；如需暴露到局域网/公网，必须同时配置 API_TOKEN
# ─────────────────────────────────────────────────────────
API_HOST  = os.getenv("API_HOST", "127.0.0.1")
API_PORT  = int(os.getenv("API_PORT", "8888"))
API_TOKEN = os.getenv("API_TOKEN", "")

_CORS_DEFAULT = "http://localhost:5173,http://127.0.0.1:5173"
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", _CORS_DEFAULT).split(",")
    if origin.strip()
]

# Binance HTTP 请求超时（秒），防止单个请求卡住整轮扫描
BINANCE_REQUEST_TIMEOUT = int(os.getenv("BINANCE_REQUEST_TIMEOUT", "35"))
SCAN_TASK_TIMEOUT_SEC   = int(os.getenv("SCAN_TASK_TIMEOUT_SEC", "300"))  # 扫描超时（150品种×5条K线，留300s余量）

# ─────────────────────────────────────────────────────────
# 扫描器配置
# ─────────────────────────────────────────────────────────
MIN_24H_VOLUME_USDT = 50_000_000
MAX_POSITIONS       = 10
SCAN_INTERVAL_SEC     = int(os.getenv("SCAN_INTERVAL_SEC",     "3600"))  # 信号扫描：1小时（4h 主周期）
SL_GUARD_INTERVAL_SEC = int(os.getenv("SL_GUARD_INTERVAL_SEC", "300"))   # 止损守护：5分钟（防行情突变）
SYMBOL_BLACKLIST    = [
    "BTCDOMUSDT",
    "DEFIUSDT",
    "PORT3USDT",
]

# 突破量能扫描（副扫描，捕捉小市值资金异动品种）
BREAKOUT_MIN_VOLUME         = float(os.getenv("BREAKOUT_MIN_VOLUME",         "5000000"))
BREAKOUT_PRICE_CHANGE_PCT   = float(os.getenv("BREAKOUT_PRICE_CHANGE_PCT",   "5.0"))
BREAKOUT_VOLUME_SPIKE_RATIO = float(os.getenv("BREAKOUT_VOLUME_SPIKE_RATIO", "3.0"))
BREAKOUT_MAX_SYMBOLS        = int(os.getenv("BREAKOUT_MAX_SYMBOLS",          "20"))
BREAKOUT_POSITION_SIZE_PCT  = float(os.getenv("BREAKOUT_POSITION_SIZE_PCT",  "0.05"))
BREAKOUT_NFR_LONG_MIN       = float(os.getenv("BREAKOUT_NFR_LONG_MIN",       "0.60"))
BREAKOUT_NFR_SHORT_MAX      = float(os.getenv("BREAKOUT_NFR_SHORT_MAX",      "0.40"))

# 突破扫描仍需 NFR 方向过滤
NET_FLOW_PERIOD = int(os.getenv("NET_FLOW_PERIOD", "10"))

# 成交量确认（用于突破扫描细筛）
VOLUME_MA_PERIOD = 20

ADD_PROFIT_PCT        = float(os.getenv("ADD_PROFIT_PCT",        "0.02"))
ADD_POSITION_SIZE_PCT = float(os.getenv("ADD_POSITION_SIZE_PCT", "0.05"))
MAX_ADD_COUNT         = int(os.getenv("MAX_ADD_COUNT",           "1"))

# ─────────────────────────────────────────────────────────
# 账户 & 仓位
# ─────────────────────────────────────────────────────────
LEVERAGE          = 5
POSITION_SIZE_PCT = 0.05

# ─────────────────────────────────────────────────────────
# 资金费率过滤
# 做多：费率 > +0.1% → 多头拥挤，跳过
# 做空：费率 < -0.1% → 空头拥挤，跳过
# ─────────────────────────────────────────────────────────
FUNDING_LONG_MAX  = float(os.getenv("FUNDING_LONG_MAX",  "0.001"))
FUNDING_SHORT_MIN = float(os.getenv("FUNDING_SHORT_MIN", "-0.001"))

# ─────────────────────────────────────────────────────────
# 均线参数（心法标配：MA5/10/30/60）
# ─────────────────────────────────────────────────────────
MA_CONVERGENCE_PCT = float(os.getenv("MA_CONVERGENCE_PCT", "0.02"))   # 四线极差 < 2% = 重合区
MA_STAND_BARS      = int(os.getenv("MA_STAND_BARS",        "3"))      # 站稳 MA60 所需连续 K 线根数
MA_STAND_WICK_TOL  = float(os.getenv("MA_STAND_WICK_TOL",  "0.003"))  # 影线容忍度 0.3%

# ─────────────────────────────────────────────────────────
# MACD 参数（标准 12/26/9）
# ─────────────────────────────────────────────────────────
MACD_FAST           = int(os.getenv("MACD_FAST",            "12"))
MACD_SLOW           = int(os.getenv("MACD_SLOW",            "26"))
MACD_SIGNAL_PERIOD  = int(os.getenv("MACD_SIGNAL",          "9"))
DIVERGENCE_LOOKBACK = int(os.getenv("DIVERGENCE_LOOKBACK",  "60"))   # 背离检测回望根数
DIVERGENCE_WINDOW   = int(os.getenv("DIVERGENCE_WINDOW",    "5"))    # 局部极值检测窗口

# ─────────────────────────────────────────────────────────
# 布林带参数
# ─────────────────────────────────────────────────────────
BB_PERIOD           = int(os.getenv("BB_PERIOD",            "20"))
BB_STD              = float(os.getenv("BB_STD",             "2.0"))
BB_UPPER_TOUCH_PCT  = float(os.getenv("BB_UPPER_TOUCH_PCT", "0.002"))  # 上下轨触及阈值 0.2%
BB_MIDDLE_TOUCH_PCT = float(os.getenv("BB_MIDDLE_TOUCH_PCT","0.015"))  # 中轨触及阈值 1.5%
BB_EXPAND_THRESHOLD = float(os.getenv("BB_EXPAND_THRESHOLD","0.10"))   # 布林口开扩张幅度下限 10%
BB_RAINBOW_BARS     = int(os.getenv("BB_RAINBOW_BARS",      "8"))      # 乌云盖顶检测根数

# ─────────────────────────────────────────────────────────
# 多周期 K 线获取数量
# ─────────────────────────────────────────────────────────
MONTHLY_KLINE_LIMIT = int(os.getenv("MONTHLY_KLINE_LIMIT", "24"))    # 月线：2年
WEEKLY_KLINE_LIMIT  = int(os.getenv("WEEKLY_KLINE_LIMIT",  "100"))   # 周线（MA60需至少60根，取100根≈2年）
DAILY_KLINE_LIMIT   = int(os.getenv("DAILY_KLINE_LIMIT",   "200"))   # 日线
H4_KLINE_LIMIT      = int(os.getenv("H4_KLINE_LIMIT",      "200"))   # 4小时
H1_KLINE_LIMIT      = int(os.getenv("H1_KLINE_LIMIT",      "200"))   # 1小时
M30_KLINE_LIMIT     = int(os.getenv("M30_KLINE_LIMIT",     "120"))   # 30分钟
M15_KLINE_LIMIT     = int(os.getenv("M15_KLINE_LIMIT",     "120"))   # 15分钟
M5_KLINE_LIMIT      = int(os.getenv("M5_KLINE_LIMIT",      "120"))   # 5分钟

# ─────────────────────────────────────────────────────────
# 超大级别缓存刷新频率（减少 API 调用）
# ─────────────────────────────────────────────────────────
WEEKLY_CACHE_SEC  = int(os.getenv("WEEKLY_CACHE_SEC",  "14400"))   # 周线缓存 4 小时
MONTHLY_CACHE_SEC = int(os.getenv("MONTHLY_CACHE_SEC", "86400"))   # 月线缓存 24 小时

# ─────────────────────────────────────────────────────────
# 动态止损最小更新阈值（避免频繁撤单重挂）
# ─────────────────────────────────────────────────────────
STOP_UPDATE_MIN_PCT = float(os.getenv("STOP_UPDATE_MIN_PCT", "0.001"))

# ─────────────────────────────────────────────────────────
# UPPER 模式锁利止损（到达出货区时随价格收紧，防止窗口期内急速反转丢失利润）
# UPPER_LOCK_MIN_PROFIT : 触发锁利的最低浮盈门槛（低于此不收紧，避免浮亏仓位乱动）
# UPPER_LOCK_BUFFER_PCT : 止损距当前价的缓冲比例（1% 留出正常波动空间）
# ─────────────────────────────────────────────────────────
UPPER_LOCK_MIN_PROFIT = float(os.getenv("UPPER_LOCK_MIN_PROFIT", "0.02"))   # 至少 2% 浮盈才启用
UPPER_LOCK_BUFFER_PCT = float(os.getenv("UPPER_LOCK_BUFFER_PCT", "0.01"))   # 当前价 ±1% 缓冲

# ─────────────────────────────────────────────────────────
# 持仓上限白名单（反转时允许超过 MAX_POSITIONS）
# ─────────────────────────────────────────────────────────
POSITION_LIMIT_WHITELIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]

# ─────────────────────────────────────────────────────────
# Lark 告警通知
# TESTNET=True  → WEBHOOK_URL_TEST
# TESTNET=False → WEBHOOK_URL_PROD
# ─────────────────────────────────────────────────────────
WEBHOOK_URL_PROD        = os.getenv("WEBHOOK_URL_PROD", "")
WEBHOOK_URL_TEST        = os.getenv("WEBHOOK_URL_TEST", "")
TIMEOUT_ALERT_THRESHOLD = int(os.getenv("TIMEOUT_ALERT_THRESHOLD", "3"))

# 开平仓交易通知（独立机器人）
TRADE_WEBHOOK_URL_PROD = os.getenv("TRADE_WEBHOOK_URL_PROD", "")
TRADE_WEBHOOK_URL_TEST = os.getenv("TRADE_WEBHOOK_URL_TEST", "")
