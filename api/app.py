from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from api.routes import account, positions, trades, signals, control, status, orders, breakout
from config import settings

app = FastAPI(title="Binance Trader API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(account.router,   prefix="/api")
app.include_router(positions.router, prefix="/api")
app.include_router(trades.router,    prefix="/api")
app.include_router(signals.router,   prefix="/api")
app.include_router(control.router,   prefix="/api")
app.include_router(status.router,    prefix="/api")
app.include_router(orders.router,    prefix="/api")
app.include_router(breakout.router,  prefix="/api")

# 生产模式：serve 前端静态文件
_dist = Path(__file__).parent.parent / "web" / "dist"
if _dist.exists():
    app.mount("/", StaticFiles(directory=str(_dist), html=True), name="static")
