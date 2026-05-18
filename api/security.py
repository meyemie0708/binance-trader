from fastapi import Header, HTTPException, status

from config import settings


def require_api_token(x_api_token: str | None = Header(default=None)) -> None:
    """Protect write endpoints when API_TOKEN is configured."""
    if not settings.API_TOKEN:
        return
    if x_api_token != settings.API_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API token",
        )
