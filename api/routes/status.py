from fastapi import APIRouter
from config import settings
from api.state import trader_state

router = APIRouter()


@router.get("/status")
def status():
    return {
        "running":       trader_state.running,
        "testnet":       settings.TESTNET,
        "scan_interval": settings.SCAN_INTERVAL_SEC,
        "last_scan_at":  trader_state.last_scan_at,
        "scan_count":    trader_state.scan_count,
    }
