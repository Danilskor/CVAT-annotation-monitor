import logging

from fastapi import FastAPI

from src.cvat_integration.monitor.monitor import MonitorService
from src.cvat_integration.downloader.downloader import DownloaderService
from src.cvat_integration.storage.xml_storage import XMLStorage
from src.cvat_integration.api_client.client import CVATClient
from src.cvat_integration.config.settings import (
    CVAT_ORGANIZATION,
    MONITOR_POLL_INTERVAL_SECONDS,
)

app = FastAPI(title="CVAT Integration API")

monitor = MonitorService()
downloader = DownloaderService()
storage = XMLStorage()
client = CVATClient()
selected_org = None
logger = logging.getLogger("uvicorn.error")
logger.setLevel(logging.DEBUG)


@app.on_event("startup")
async def startup_sync():
    global selected_org
    monitor.start_background_updates(MONITOR_POLL_INTERVAL_SECONDS)
    if not CVAT_ORGANIZATION:
        return

    selected_org = CVAT_ORGANIZATION

    try:
        client.set_organization(CVAT_ORGANIZATION)
        monitor.set_organization(CVAT_ORGANIZATION)
        downloader.set_organization(CVAT_ORGANIZATION)
        monitor.check_and_update_tasks()
        logger.info(
            "Initial task sync completed for organization '%s'.",
            CVAT_ORGANIZATION,
        )
    except Exception:
        logger.exception(
            "Failed to perform initial sync for organization '%s'", CVAT_ORGANIZATION
        )


@app.on_event("shutdown")
async def shutdown_cleanup():
    monitor.stop_background_updates()


@app.get("/organizations")
def get_organizations():
    """Return organizations available to the configured CVAT account.

    Returns:
        dict: Response payload containing the organizations list or an error.
    """
    try:
        orgs = client.get_organizations()
        return {"organizations": orgs}
    except Exception as e:
        return {"error": str(e)}


@app.post("/set_organization/{org_slug}")
def set_organization(org_slug: str):
    """Set the organization slug used for downstream operations.

    Args:
        org_slug: Organization identifier accepted by CVAT.

    Returns:
        dict: Confirmation message describing the applied organization.
    """
    global selected_org
    selected_org = org_slug
    client.set_organization(org_slug)
    monitor.set_organization(org_slug)  # Обновить в мониторе
    downloader.set_organization(org_slug)  # Обновить в downloader
    monitor.start_background_updates(MONITOR_POLL_INTERVAL_SECONDS)
    monitor.check_and_update_tasks()
    return {"message": f"Organization set to {org_slug}"}


@app.get("/tasks")
def get_tasks():
    """Return cached task metadata stored in the XML repository.

    Returns:
        list[dict]: Tasks previously synchronized by the monitor.
    """
    return storage.get_all_tasks()


@app.post("/monitor/check")
def check_tasks():
    """Trigger a synchronous task status refresh.

    Returns:
        dict: Confirmation message stating that monitoring ran.
    """
    monitor.check_and_update_tasks()
    return {"message": "Tasks checked and updated"}


@app.post("/download/completed")
def download_completed():
    """Download archives for all completed tasks.

    Returns:
        dict: Confirmation message describing the download operation.
    """
    downloader.download_completed_tasks()
    return {"message": "Completed tasks downloaded"}


@app.post("/download/{task_id}")
def download_task(task_id: int):
    """Download an archive for a specific task.

    Args:
        task_id: Identifier of the task to export.

    Returns:
        dict: Confirmation message describing the downloaded task.
    """
    downloader.download_task_by_id(task_id)
    return {"message": f"Task {task_id} downloaded"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
