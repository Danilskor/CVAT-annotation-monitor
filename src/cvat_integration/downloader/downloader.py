import os
from typing import Optional

from src.cvat_integration.api_client.client import CVATClient
from src.cvat_integration.storage.xml_storage import XMLStorage
from src.cvat_integration.config.settings import (
    CVAT_EXPORT_FORMAT,
    CVAT_ORGANIZATION,
    DOWNLOAD_DIR,
)


class DownloaderService:
    def __init__(self):
        self.client = CVATClient()
        self.storage = XMLStorage()
        os.makedirs(DOWNLOAD_DIR, exist_ok=True)
        if CVAT_ORGANIZATION:
            self.set_organization(CVAT_ORGANIZATION)

    def set_organization(self, org_slug: Optional[str]) -> None:
        self.client.set_organization(org_slug)

    def download_completed_tasks(self):
        """Download dataset archives for every completed task.

        Returns:
            None: The result is communicated via console messages.
        """
        tasks = self.storage.get_all_tasks()
        for task in tasks:
            if task["status"] == "completed":
                task_id = task["id"]
                file_path = os.path.join(DOWNLOAD_DIR, f"task_{task_id}_data.zip")
                if not os.path.exists(file_path):
                    try:
                        data = self.client.download_task_data(
                            task_id, format=CVAT_EXPORT_FORMAT
                        )
                        with open(file_path, "wb") as f:
                            f.write(data)
                        print(f"Downloaded task {task_id} to {file_path}")
                    except Exception as e:
                        print(f"Error downloading task {task_id}: {e}")

    def download_task_by_id(self, task_id):
        """Download a dataset archive for a single task.

        Args:
            task_id: Identifier of the task to export.

        Returns:
            None: The result is communicated via console messages.
        """
        file_path = os.path.join(DOWNLOAD_DIR, f"task_{task_id}_data.zip")
        try:
            data = self.client.download_task_data(task_id, format=CVAT_EXPORT_FORMAT)
            with open(file_path, "wb") as f:
                f.write(data)
            print(f"Downloaded task {task_id} to {file_path}")
        except Exception as e:
            print(f"Error downloading task {task_id}: {e}")


if __name__ == "__main__":
    downloader = DownloaderService()
    downloader.download_completed_tasks()
