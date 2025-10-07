import os
from dotenv import load_dotenv

load_dotenv()

# Конфигурация
CVAT_URL = os.getenv("CVAT_URL", "http://your-cvat-server")
CVAT_TOKEN = os.getenv("CVAT_TOKEN", "your-token")
CVAT_ORGANIZATION = os.getenv("CVAT_ORGANIZATION")
XML_STORAGE_PATH = "data/tasks_status.xml"
DOWNLOAD_DIR = "data/downloads"
REPORTS_DIR = "data/reports"
MONITOR_POLL_INTERVAL_SECONDS = int(os.getenv("MONITOR_POLL_INTERVAL_SECONDS", "1"))
