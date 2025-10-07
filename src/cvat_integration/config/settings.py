import os
from typing import Optional

from dotenv import load_dotenv

load_dotenv()


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        raise RuntimeError(f"Environment variable '{name}' must be set")
    return value


def _optional_env(name: str, default: Optional[str] = None) -> Optional[str]:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value


def _int_env(name: str, *, default: Optional[int] = None) -> int:
    raw_value = os.getenv(name)
    if raw_value is None or raw_value.strip() == "":
        if default is None:
            raise RuntimeError(f"Environment variable '{name}' must be set")
        return default

    try:
        return int(raw_value)
    except ValueError as exc:
        raise RuntimeError(f"Environment variable '{name}' must be an integer") from exc


CVAT_URL: str = _require_env("CVAT_URL")
CVAT_TOKEN: str = _require_env("CVAT_TOKEN")
CVAT_ORGANIZATION: Optional[str] = _optional_env("CVAT_ORGANIZATION")

XML_STORAGE_PATH: str = (
    _optional_env("XML_STORAGE_PATH", "data/tasks_status.xml")
    or "data/tasks_status.xml"
)
DOWNLOAD_DIR: str = _optional_env("DOWNLOAD_DIR", "data/downloads") or "data/downloads"
REPORTS_DIR: str = _optional_env("REPORTS_DIR", "data/reports") or "data/reports"

MONITOR_POLL_INTERVAL_SECONDS: int = _int_env(
    "MONITOR_POLL_INTERVAL_SECONDS", default=60
)

CVAT_EXPORT_FORMAT: str = _optional_env("CVAT_EXPORT_FORMAT", "COCO 1.0") or "COCO 1.0"
