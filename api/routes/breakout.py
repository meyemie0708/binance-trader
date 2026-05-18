from fastapi import APIRouter
from api.state import trader_state

router = APIRouter()


@router.get("/breakout")
def breakout():
    return {
        "data": trader_state.breakout_symbols,
        "updated_at": trader_state.last_scan_at,
    }
