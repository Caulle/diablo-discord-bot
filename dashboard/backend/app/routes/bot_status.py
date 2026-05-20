from typing import Literal
import logging
import subprocess

from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_settings

router = APIRouter(prefix="/bot", tags=["bot"])
logger = logging.getLogger("dashboard.bot_status")


class BotStatusResponse(BaseModel):
    status: Literal["online", "offline"]


def _service_is_active(service_name: str) -> bool:
    if not service_name:
        return False

    try:
        result = subprocess.run(
            ["systemctl", "is-active", "--quiet", service_name],
            check=False,
            timeout=2.0,
        )
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("Bot service status check failed: service=%s error=%s", service_name, exc)
        return False

    return result.returncode == 0


@router.get("/status", response_model=BotStatusResponse)
def get_bot_status() -> BotStatusResponse:
    service_name = get_settings().bot_service_name
    is_active = _service_is_active(service_name)
    status = "online" if is_active else "offline"
    logger.info("Bot service status checked: service=%s status=%s", service_name, status)
    return BotStatusResponse(status=status)
