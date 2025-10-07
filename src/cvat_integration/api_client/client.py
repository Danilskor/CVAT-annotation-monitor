import json
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from cvat_sdk import Client

from src.cvat_integration.config.settings import (
    CVAT_EXPORT_FORMAT,
    CVAT_TOKEN,
    CVAT_URL,
)


class CVATClient:
    def __init__(self, *, check_server_version: bool = False):
        base_url = CVAT_URL.rstrip("/")
        self.client = Client(url=base_url, check_server_version=check_server_version)
        self.client.api_client.set_default_header(
            "Authorization", f"Token {CVAT_TOKEN}"
        )
        self.organization: Optional[str] = None

    def set_organization(self, org_slug: Optional[str]):
        """Set the organization slug used for subsequent requests.

        Args:
            org_slug: Organization slug to scope API calls. Pass ``None`` to
                clear the organization context.
        """
        self.organization = org_slug
        self.client.organization_slug = org_slug

    def get_organizations(self) -> List[Dict[str, Any]]:
        """Return organizations available to the authenticated user.

        Returns:
            List[Dict[str, Any]]: Raw organization payloads returned by CVAT.
        """
        organizations = self.client.organizations.list()
        return [org._model.to_dict() for org in organizations]

    def get_projects(self) -> List[Dict[str, Any]]:
        """Retrieve projects visible to the authenticated user.

        Returns:
            List[Dict[str, Any]]: Project payloads returned by CVAT.
        """
        projects = self.client.projects.list()
        return [project._model.to_dict() for project in projects]

    def get_tasks(self, project_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Collect tasks, optionally filtered by project identifier.

        Args:
            project_id: CVAT project identifier used to limit the result set.

        Returns:
            List[Dict[str, Any]]: Task payloads retrieved via the REST API.
        """
        tasks_api = self.client.api_client.tasks_api

        # Ensure deterministic pagination to cover the entire dataset
        params: Dict[str, Any] = {"page_size": 100}
        if project_id is not None:
            params["project_id"] = project_id

        page = 1
        results: List[Dict[str, Any]] = []

        while True:
            _, response = tasks_api.list(
                page=page,
                _parse_response=False,
                _check_status=True,
                **params,
            )

            payload = json.loads(response.data.decode("utf-8"))
            results.extend(payload.get("results", []))

            if not payload.get("next"):
                break

            page += 1

        return results

    def get_task_status(self, task_id: int) -> Dict[str, Any]:
        """Fetch the latest task details from CVAT.

        Args:
            task_id: Identifier of the task to fetch.

        Returns:
            Dict[str, Any]: Task payload containing status, progress, and meta.
        """
        task = self.client.tasks.retrieve(task_id)
        return task._model.to_dict()

    def get_jobs_for_task(self, task_id: int) -> List[Dict[str, Any]]:
        """Fetch jobs that belong to a particular task.

        Args:
            task_id: Identifier of the task whose jobs should be retrieved.

        Returns:
            List[Dict[str, Any]]: Job payloads associated with the task.
        """
        jobs_api = self.client.api_client.jobs_api

        page = 1
        params: Dict[str, Any] = {"task_id": task_id, "page_size": 100}
        jobs: List[Dict[str, Any]] = []

        while True:
            _, response = jobs_api.list(
                page=page,
                _parse_response=False,
                _check_status=True,
                **params,
            )

            payload = json.loads(response.data.decode("utf-8"))
            jobs.extend(payload.get("results", []))

            if not payload.get("next"):
                break

            page += 1

        return jobs

    def download_task_data(self, task_id: int, format: Optional[str] = None) -> bytes:
        """Download the dataset archive for a task in the desired format.

        Args:
            task_id: Identifier of the task whose dataset should be downloaded.
            format: CVAT export format name. If ``None``, the configured
                ``CVAT_EXPORT_FORMAT`` is used.

        Returns:
            bytes: Binary contents of the exported dataset archive.
        """
        task = self.client.tasks.retrieve(task_id)

        export_format = format or CVAT_EXPORT_FORMAT

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir) / f"task_{task_id}_dataset.zip"
            task.export_dataset(format_name=export_format, filename=tmp_path)
            return tmp_path.read_bytes()


if __name__ == "__main__":
    client = CVATClient()
    print("Organizations:", client.get_organizations())
