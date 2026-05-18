# Binance 合约自动交易系统

基于 Python + FastAPI + Vue 3 的币安 USDT-M 永续合约量化交易系统。交易逻辑基于布林带 + 多周期均线 + MACD 背离的实战心法体系，支持全市场动态扫描、多级周期联动信号过滤、MA60 追踪止损 + BB 位置动态出场，并提供实时 Web 可视化看板与 Lark 告警。

---

## 功能特性

- **全市场扫描**：自动筛选 24h 成交量 ≥ 5000 万 USDT 品种，按量能降序优先，前 150 名并发扫描
- **多周期联动**：周线超大背景 → 日线大方向 → 4h 波段信号 → 1h 入场确认 → 30m/15m 精确过滤
- **布林带三件套**：BB 口开方向 + 位置判断（上轨/中轨/下轨）+ 乌云盖顶识别
- **MACD 背离入场**：二次底/顶背离检测，与均线重合信号互为补充
- **MA60 追踪止损**：4h MA60 为生命线，止损只收紧不放宽；止损挂单失败立即强制平仓
- **BB 位置动态出场**：HOLDING（握紧）→ MIDDLE（缩1周期判断）→ UPPER（缩2周期出货，5m 三级共振）
- **UPPER 锁利保护**：到达出货区时止损收紧至当前价 ±1%，防止 5 分钟窗口期内急速反转归零
- **突破品种扫描**：独立检测小市值资金异动品种，量能倍数 ≥ 3x + NFR 方向明确
- **加仓机制**：浮盈 ≥ 2% 触发一次加仓，加仓后止损上移至新均价（保本保护）
- **信号反转平仓**：持仓方向与最新信号相反时自动平仓，白名单品种（BTC/ETH/SOL）可超限反手
- **大量级拆单**：开仓/平仓/止损单均按 `MARKET_LOT_SIZE.maxQty` 自动拆单，避免超量报错
- **Web 看板**：实时展示资产、持仓浮盈、挂单、信号详情、突破品种，支持手动平仓与撤单

---

## 技术栈

| 层级 | 技术 |
|------|------|
| 交易所 API | python-binance 1.0.x，USDT-M 永续合约接口 |
| 后端 | Python 3.11+，FastAPI，uvicorn |
| 数据处理 | pandas |
| 日志 | loguru（按日轮转，保留 30 天） |
| 前端 | Vue 3 + Vite，纯 JS，无 UI 框架 |
| 通信 | REST + 30s 轮询 |
| 告警 | Lark（飞书国际版）Webhook |

---

## 项目结构

```
binance-trader/
├── client/
│   └── binance_client.py        # 币安 API 封装（下单、查询、止损、持仓）
├── config/
│   └── settings.py              # 全局参数（杠杆、仓位、策略参数等）
├── scanner/
│   └── market_scanner.py        # 全市场品种扫描、并发信号计算、突破品种检测
├── strategy/
│   └── bb_ma_strategy.py        # 核心策略：布林带 + 多周期均线 + MACD 背离
├── order/
│   └── order_manager.py         # 开多/开空/加仓/平仓，止损拆单挂单
├── monitor/
│   ├── sl_guard.py              # 动态止损守护（MA60 追踪 + BB 位置出场）
│   ├── ip_guard.py              # 公网 IP 变更监控
│   └── daily_report.py          # 每日 09:00 日报
├── api/
│   ├── app.py                   # FastAPI 应用入口，CORS 配置
│   ├── deps.py                  # 依赖注入（共享 BinanceClient）
│   ├── state.py                 # 运行时状态（启动时间、扫描次数、突破品种列表）
│   └── routes/
│       ├── account.py           # GET /api/account
│       ├── positions.py         # GET /api/positions
│       ├── trades.py            # GET /api/trades
│       ├── signals.py           # GET /api/signals
│       ├── breakout.py          # GET /api/breakout
│       ├── orders.py            # GET /api/orders  DELETE /api/orders/{id}
│       ├── status.py            # GET /api/status
│       └── control.py           # POST /api/positions/{symbol}/close
├── utils/
│   ├── logger.py                # loguru 日志配置
│   ├── notifier.py              # 分级告警（Lark Webhook）
│   ├── risk_profile.py          # 持仓风控画像（BB 位置 + MA60 止损价）
│   ├── trade_recorder.py        # 本地交易记录（data/trades.csv）
│   └── trade_lock.py            # 全局交易锁（防止并发开仓冲突）
├── web/                         # Vue 3 前端
│   └── src/
│       ├── views/Dashboard.vue  # 主看板页面
│       └── components/
│           ├── AccountCard.vue   # 资产卡片
│           ├── PositionTable.vue # 持仓表格（含手动平仓）
│           ├── OrderTable.vue    # 挂单表格（含撤单）
│           ├── SignalBoard.vue   # 信号看板
│           ├── BreakoutBoard.vue # 突破品种看板
│           └── TradeHistory.vue  # 当日交易记录
├── data/
│   ├── trades.csv               # 本地交易记录（自动生成）
│   └── add_counts.json          # 加仓次数持久化（重启后恢复）
├── logs/                        # 运行日志（自动生成）
├── server.py                    # 生产入口：交易主循环 + API 同时启动
├── main.py                      # 纯交易入口（不含 Web）
├── requirements.txt
├── .env                         # 密钥与运行配置（不入 Git）
└── .env.example                 # 配置模板
```

---

## 快速开始

### 1. 环境准备

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env`（最小配置）：

```env
BINANCE_API_KEY=your_api_key_here
BINANCE_API_SECRET=your_api_secret_here
TESTNET=True                     # 改为 False 使用真实账户
```

可选配置（Lark 告警）：

```env
# 告警机器人（系统异常 + 每日日报）
WEBHOOK_URL_PROD=https://open.larksuite.com/open-apis/bot/v2/hook/xxx
WEBHOOK_URL_TEST=https://open.larksuite.com/open-apis/bot/v2/hook/xxx

# 交易机器人（开仓、平仓事件）
TRADE_WEBHOOK_URL_PROD=https://open.larksuite.com/open-apis/bot/v2/hook/xxx
TRADE_WEBHOOK_URL_TEST=https://open.larksuite.com/open-apis/bot/v2/hook/xxx
```

> 测试网密钥申请：https://testnet.binancefuture.com

### 3. 启动系统

**方式一：交易主循环 + Web API 同时启动（推荐）**

```bash
.venv/bin/python server.py
```

后台运行：

```bash
nohup .venv/bin/python server.py > logs/server.log 2>&1 &
```

**方式二：仅启动交易主循环**

```bash
.venv/bin/python main.py
```

### 4. 启动前端看板

```bash
cd web && npm install && npm run dev
```

浏览器访问 `http://localhost:5173`。

---

## 定时任务一览

系统内共有以下定时任务，各自独立运行：

| 任务 | 间隔 | 运行位置 | 说明 |
|------|------|----------|------|
| **信号扫描主循环** | 1 小时 | `server.py` 主线程 | 拉取 150+ 品种多周期 K 线，计算 BB+MA+MACD 信号，执行开平仓 |
| **止损守护 sl_guard** | 5 分钟 | `server.py` 独立线程 | 检查并更新所有持仓止损单，处理 UPPER/MIDDLE 出场决策，UPPER 模式收紧锁利止损 |
| **持仓变化监控** | 1 分钟 | `server.py` 独立线程 | 检测止损/止盈触发，平仓后立即推送通知，不等主扫描周期 |
| **周线超大趋势缓存** | 4 小时 | `bb_ma_strategy` 内部 | 周线 K 线结果缓存，同一品种 4 小时内直接读缓存，减少 API 调用 |
| **日报推送** | 每天 09:00 | `monitor/daily_report` | 主循环每轮检测时间窗口，当天命中后发送，只发一次 |
| **无信号心跳告警** | ≥4 小时未开仓触发 | `server.py` 主循环末尾 | 超过 4 小时无新开仓时发 INFO 通知，证明服务在跑但无符合条件信号，自身冷却 4 小时 |

**时间线示意：**

```
0min   1min        5min                      60min
|      |           |                          |
|      持仓监控    sl_guard                   信号扫描
|      (快速感知   (止损更新 / 出场决策 /     (开平仓决策)
|       平仓通知)   UPPER 锁利)
```

---

## 交易逻辑详解

### 一、周期体系

系统使用多级周期联动，从大到小逐层过滤：

| 周期 | 用途 | 获取时机 |
|------|------|---------|
| **周线** | 超大方向约束（BULL/BEAR/NEUTRAL），结果缓存 4 小时 | 信号扫描时，缓存未过期则复用 |
| **日线** | 大方向：均线排列 + MACD 背离 | 每轮扫描实时拉取 |
| **4 小时** | 波段入场主层：均线重合 + BB 口开 + 站稳 MA60 + MACD 背离 | 每轮扫描实时拉取 |
| **1 小时** | 入场确认：方向一致 + 站稳 MA60 | 4h 信号通过后懒加载 |
| **30 分钟** | 方向过滤（清晰反向则拒绝入场） | 4h 信号通过后懒加载 |
| **15 分钟** | 微观过滤（清晰反向则拒绝入场）；UPPER 出场二次确认 | 4h 信号通过后懒加载 / sl_guard 出场决策 |
| **5 分钟** | UPPER 出场三级共振最终确认 | sl_guard 出场决策时获取 |

> **懒加载设计**：扫描 150 个品种时，只有通过 4h 信号过滤的品种才会继续拉取 1h/30m/15m，大幅减少 API 调用量（~60%）。

---

### 二、开仓信号

#### 品种来源

**常规品种（信号扫描）**
- 24h 成交量 ≥ 5000 万 USDT，按量能降序，取前 150 名
- 并发扫描（8 线程），每币种拉取日线 + 4h（有信号时再拉 1h/30m/15m）

**突破品种（资金异动扫描）**
- 成交量在 500 万～5000 万之间，且 24h 涨跌幅 ≥ 5%
- 近期量 / 均量（20 周期 MA）≥ 3 倍，且 NFR 方向明确
  - NFR ≥ 0.60 → 做多候选；NFR ≤ 0.40 → 做空候选

#### 信号过滤链

```
周线超大方向（BULL / BEAR / NEUTRAL，缓存 4h）
  └─ 日线大方向（UP / DOWN / NONE）
       └─ 4h 波段信号（均线排列 + BB 口开 + 站稳 MA60 + MACD 背离）
            └─ 安全过滤（乌云盖顶 / 大跌预警 / 资金费率）
                 └─ 1h 入场确认（方向一致 + 站稳 MA60）
                      └─ 30m/15m 微观过滤（清晰反向则拒绝）
                           └─ 信号 LONG / SHORT
```

#### 做多条件

| 层级 | 条件 | 说明 |
|------|------|------|
| 周线 | `super_trend != BEAR` | 不在周线空头环境中做多 |
| 日线 | `daily_bias != DOWN` | 日线不明确看空 |
| 4h | 收盘 > MA60，站稳 MA60 | 价格在生命线上方 |
| 4h | 均线排列 UP/CONVERGING 或 MACD 底背离 | 趋势方向或背离触发 |
| 4h | BB 口开向上（SQUEEZE 状态需同时有 MACD 底背离） | 行情启动信号 |
| 4h | 价格未偏离 MA60 超过 15% | 避免追高 |
| 4h | 非布林上轨区域 | 上轨是出货区，不追多 |
| 安全 | 无乌云盖顶，无大跌预警 | 顶部形态过滤 |
| 安全 | 资金费率 ≤ +0.1% | 避免多头拥挤 |
| 1h | 收盘 > MA60，站稳 MA60 | 低周期方向确认 |
| 30m/15m | 均线方向不为清晰反向 | 微观不反对 |

做空条件对称，周线 / 日线方向相反，价格在 MA60 下方。

#### 无预兆 MA60 突破

前一根 K 线在 MA60 一侧，当根收盘突破并站稳（影线容忍 0.3%，距 MA60 ≤ 5%），直接触发追多/追空信号，无需等待均线重合。

---

### 三、开仓执行

#### 仓位计算

| 品种类型 | 保证金占比 | 杠杆 | 名义价值 |
|---------|-----------|------|---------|
| 常规信号品种 | 账户 5% | 5x | 账户 25% |
| 突破品种 | 账户 5% | 5x | 账户 25% |
| 加仓单 | 账户 5% | 5x | 账户 25% |

最大同时持仓 10 个，满仓保证金占用约 50%，留足缓冲。

#### 开仓流程

```
计算数量（按 MARKET_LOT_SIZE.stepSize 对齐）
  └─ 市价单开仓（超过 maxQty 自动拆单）
       └─ 从持仓快照获取实际成交均价
            └─ 计算 4h MA60 止损价（止损价不得劣于入场价，否则用 1.5% 固定止损）
                 └─ 挂 STOP_MARKET 止损单（超量自动拆单）
                      └─ 挂单失败 → 立即市价平仓（不持裸仓）
```

---

### 四、止损逻辑

**止损基准：4h MA60**（生命线，心法第9条）

- 多仓止损 = 4h MA60（如果 MA60 < 入场价，则改用入场价 × 98.5%）
- 空仓止损 = 4h MA60（如果 MA60 > 入场价，则改用入场价 × 101.5%）

**止损守护（每 5 分钟检查）**

- 止损只收紧不放宽：LONG 止损只上调，SHORT 止损只下调
- 止损价已被市价穿越时，立即强制市价平仓 + 告警
- 所有旧止损单（拆单产生的多个）在更新时全部撤销再重挂
- 乌云盖顶时额外将止损收紧至当前价 1% 内
- **UPPER 锁利**：到达 BB 上轨/下轨且浮盈 ≥ 2% 时，止损收紧至当前价 ±1% 缓冲，防止出货区急速反转导致利润归零

---

### 五、持仓出场（BB 位置模式）

止损守护线程每 5 分钟根据 4h 布林带位置判断出场时机：

| 模式 | 触发条件 | 操作 |
|------|---------|------|
| **HOLDING** | 价格在中轨与上轨之间（上涨途中） | 撤所有止盈单，握紧筹码 |
| **MIDDLE** | 价格触及 4h 中轨 | 缩1周期（→1h）：1h 反向 + 15m 确认则割肉；1h 同向则继续持有等上轨 |
| **UPPER** | 价格触及 4h 上轨（多）/ 下轨（空） | 缩2周期（→30m+15m+5m）：满足出货条件则市价平仓；30m 同向则继续走一波 |

**UPPER 出货触发条件（满足其中之一）：**
- A. 30m 反向 + （4h 顶背离 或 15m 也反向）
- B. 30m 反向 + 15m 反向 + 5m 也反向（三级共振，高确定性）

---

### 六、加仓逻辑

- 触发条件：浮盈 / 保证金 ≥ 2%，且同品种加仓次数未达上限（默认 1 次）
- 加仓量：账户 5% 保证金
- 加仓后：撤旧止损单 → 按新均价重新计算 MA60 止损 → 滚仓保本（止损不得劣于新均价）
- 加仓次数持久化到 `data/add_counts.json`，重启后不重复加仓

---

### 七、平仓逻辑

| 触发方式 | 说明 |
|---------|------|
| STOP_MARKET 触发 | 价格触及 MA60 止损价 |
| 信号反转 | 持仓方向与最新 4h 信号相反，系统自动平仓（白名单品种允许超限反手） |
| BB 中轨割肉 | 踩中轨 + 1h 反向 + 15m 确认，sl_guard 主动市价平仓 |
| BB 上轨出货 | 到达上轨 + 30m 反向 + 15m/5m 三级共振或顶背离确认，sl_guard 主动市价平仓 |
| 手动平仓 | Web 看板手动触发 |

---

## 参数配置

所有参数在 `config/settings.py` 中统一管理，支持通过 `.env` 环境变量覆盖。

### 基础配置

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `MIN_24H_VOLUME_USDT` | 5000 万 | 常规品种 24h 成交量门槛 |
| `MAX_POSITIONS` | 10 | 最大同时持仓数 |
| `SCAN_INTERVAL_SEC` | 3600 | 主扫描间隔（秒），配合 4h 主周期 |
| `SL_GUARD_INTERVAL_SEC` | 300 | 止损守护间隔（秒） |
| `LEVERAGE` | 5 | 杠杆倍数 |
| `POSITION_SIZE_PCT` | 0.05 | 单仓保证金占账户比例（5%） |
| `SYMBOL_BLACKLIST` | `[BTCDOMUSDT, DEFIUSDT, PORT3USDT]` | 永久排除品种 |
| `POSITION_LIMIT_WHITELIST` | `[BTCUSDT, ETHUSDT, SOLUSDT]` | 反转时可突破持仓上限的品种 |

### 突破品种配置

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `BREAKOUT_MIN_VOLUME` | 500 万 | 突破品种最低 24h 成交量 |
| `BREAKOUT_PRICE_CHANGE_PCT` | 5.0% | 24h 涨跌幅粗筛门槛 |
| `BREAKOUT_VOLUME_SPIKE_RATIO` | 3.0x | 近期量 / 均量细筛门槛 |
| `BREAKOUT_MAX_SYMBOLS` | 20 | 每轮最多纳入突破品种数 |
| `BREAKOUT_POSITION_SIZE_PCT` | 0.05 | 突破品种仓位比例 |
| `BREAKOUT_NFR_LONG_MIN` | 0.60 | 突破做多 NFR 门槛 |
| `BREAKOUT_NFR_SHORT_MAX` | 0.40 | 突破做空 NFR 门槛 |

### 加仓配置

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `ADD_PROFIT_PCT` | 0.02 | 触发加仓的浮盈门槛（2%） |
| `ADD_POSITION_SIZE_PCT` | 0.05 | 加仓单保证金占账户比例（5%） |
| `MAX_ADD_COUNT` | 1 | 同品种最大加仓次数 |

### 均线参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `MA_CONVERGENCE_PCT` | 0.02 | MA5/10/30/60 四线极差 < 2% 判定为重合区 |
| `MA_STAND_BARS` | 3 | 判定"站稳 MA60"所需连续 K 线根数 |
| `MA_STAND_WICK_TOL` | 0.003 | 站稳 MA60 的影线容忍度（0.3%） |

### 布林带参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `BB_PERIOD` | 20 | 布林带周期 |
| `BB_STD` | 2.0 | 布林带标准差倍数 |
| `BB_UPPER_TOUCH_PCT` | 0.002 | 触及上/下轨的阈值（0.2%） |
| `BB_MIDDLE_TOUCH_PCT` | 0.015 | 触及中轨的阈值（1.5%） |
| `BB_EXPAND_THRESHOLD` | 0.10 | BB 口开判定最低扩张幅度（10%） |
| `BB_RAINBOW_BARS` | 8 | 乌云盖顶检测回望根数 |

### MACD 参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `MACD_FAST` | 12 | MACD 快线 EMA 周期 |
| `MACD_SLOW` | 26 | MACD 慢线 EMA 周期 |
| `MACD_SIGNAL_PERIOD` | 9 | MACD 信号线周期 |
| `DIVERGENCE_LOOKBACK` | 60 | 背离检测回望根数 |
| `DIVERGENCE_WINDOW` | 5 | 局部极值检测窗口 |

### 资金费率过滤

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `FUNDING_LONG_MAX` | 0.001 | 做多资金费率上限（> 0.1% 则跳过） |
| `FUNDING_SHORT_MIN` | -0.001 | 做空资金费率下限（< -0.1% 则跳过） |

### 止损 / 锁利配置

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `WEEKLY_CACHE_SEC` | 14400 | 周线超大方向缓存时间（4 小时） |
| `STOP_UPDATE_MIN_PCT` | 0.001 | 止损更新最小变化阈值，避免频繁撤单重挂 |
| `UPPER_LOCK_MIN_PROFIT` | 0.02 | UPPER 锁利止损触发最低浮盈（2%） |
| `UPPER_LOCK_BUFFER_PCT` | 0.01 | UPPER 锁利止损距当前价缓冲（1%） |

---

## 告警系统

两组独立 Lark 机器人，测试网与实盘各自独立 Webhook：

**告警机器人**（系统异常 + 日报）

| 级别 | 冷却时间 | 触发场景 |
|------|---------|---------|
| ERROR | 15 分钟 | 市价平仓失败、止损挂单失败、仓位无止损且补挂失败、公网 IP 变更 |
| WARNING | 30 分钟 | 扫描周期连续超时 ≥ N 次 |
| INFO | 无冷却 | 止损补挂成功 |
| INFO | 4 小时冷却 | 超过 4 小时未开新仓（心跳通知，证明服务正常运行） |
| 日报 | 每日 09:00 | 当前本金、昨日收益额/收益率、累计收益额 |

**交易机器人**（开平仓全流程，无冷却）

| 消息类型 | 触发场景 |
|---------|---------|
| 开仓通知 | 市价开仓成功，含入场价、数量、止损价、风控模式 |
| 加仓通知 | 加仓成功，含新均价、新数量、新止损价 |
| 平仓通知 | 任何方式平仓，含成本价、平仓价、估算盈亏 |
| 止损补挂 | 无止损单时补挂成功 |
| 深度亏损 | 止损价穿越市价，强制平仓 |

路由规则：`TESTNET=True` → `*_TEST`；`TESTNET=False` → `*_PROD`。

---

## API 接口

后端服务默认运行在 `http://localhost:8888`。

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/account` | GET | 账户资产（余额、浮盈、当日已实现盈亏） |
| `/api/positions` | GET | 当前所有持仓（含标记价、浮盈率、入场价） |
| `/api/orders` | GET | 当前止损挂单 |
| `/api/orders/{order_id}` | DELETE | 撤销指定挂单 |
| `/api/trades` | GET | 当日交易记录 |
| `/api/signals` | GET | 当前信号扫描结果（含各周期指标详情） |
| `/api/breakout` | GET | 突破品种列表（含量能倍数、NFR、涨跌幅） |
| `/api/status` | GET | 系统状态（运行状态、扫描次数、最后扫描时间） |
| `/api/positions/{symbol}/close` | POST | 手动平仓指定品种 |

---

## 注意事项

- **单向持仓模式**：系统仅支持单向持仓（One-way Mode），请在币安合约设置中关闭双向持仓（Hedge Mode）
- **实盘 IP 白名单**：接入实盘时请在币安 API 管理页面配置服务器 IP；系统内置 IP 变更监控
- **测试网先行**：建议先在测试网充分验证策略行为，再切换至真实环境（`.env` 中 `TESTNET=False`）
- **资金风险**：量化交易存在亏损风险，合理设置仓位比例和杠杆
- **API 密钥安全**：`.env` 文件已加入 `.gitignore`，请勿将密钥提交至代码仓库
