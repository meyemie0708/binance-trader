from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class TraderState:
    running: bool = False
    last_scan_at: str = ""
    scan_count: int = 0
    started_at: Optional[datetime] = None
    breakout_symbols: list = field(default_factory=list)


trader_state = TraderState()
