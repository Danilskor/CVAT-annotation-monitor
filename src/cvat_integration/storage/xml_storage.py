import xml.etree.ElementTree as ET
from typing import Iterable, List, Optional

from src.cvat_integration.config.settings import XML_STORAGE_PATH


class XMLStorage:
    def __init__(self, file_path=XML_STORAGE_PATH):
        self.file_path = file_path
        self._ensure_file_exists()

    def _ensure_file_exists(self):
        try:
            ET.parse(self.file_path)
        except (FileNotFoundError, ET.ParseError):
            root = ET.Element("tasks_status")
            tree = ET.ElementTree(root)
            tree.write(self.file_path, encoding="utf-8", xml_declaration=True)

    def get_all_tasks(self):
        """Load every task entry stored in the XML file.

        Returns:
            list[dict]: Task payloads with status and job metadata.
        """
        tree = ET.parse(self.file_path)
        root = tree.getroot()
        tasks = []
        for task_elem in root:
            task = {
                "id": task_elem.get("id"),
                "status": task_elem.get("status"),
                "progress": task_elem.get("progress"),
                "annotator": task_elem.get("annotator"),
                "jobs": self._deserialize_jobs(task_elem),
            }
            tasks.append(task)
        return tasks

    def update_task(
        self,
        task_id,
        status,
        progress,
        annotator,
        jobs: Optional[Iterable[dict]] = None,
    ):
        """Insert or update a task node in the XML tree.

        Args:
            task_id: Task identifier used as the XML node key.
            status: Current CVAT task status.
            progress: Completion percentage reported by CVAT.
            annotator: Username of the assigned annotator.
            jobs: Optional job payloads to persist alongside the task.
        """
        tree = ET.parse(self.file_path)
        root = tree.getroot()
        task_elem = None
        for elem in root:
            if elem.get("id") == str(task_id):
                task_elem = elem
                break
        if task_elem is None:
            task_elem = ET.SubElement(root, "task")
            task_elem.set("id", str(task_id))
        task_elem.set("status", status)
        task_elem.set("progress", str(progress))
        task_elem.set("annotator", annotator)
        self._serialize_jobs(task_elem, jobs)
        tree.write(self.file_path, encoding="utf-8", xml_declaration=True)

    def get_task(self, task_id):
        """Return a task entry that matches the provided identifier.

        Args:
            task_id: Task identifier to look up.

        Returns:
            Optional[dict]: Stored task payload or ``None`` if missing.
        """
        tasks = self.get_all_tasks()
        for task in tasks:
            if task["id"] == str(task_id):
                return task
        return None

    def _serialize_jobs(
        self, task_elem: ET.Element, jobs: Optional[Iterable[dict]]
    ) -> None:
        for child in list(task_elem.findall("job")):
            task_elem.remove(child)

        if not jobs:
            return

        for job in jobs:
            job_elem = ET.SubElement(task_elem, "job")
            job_elem.set("id", str(job.get("id", "")))
            for key in ("state", "stage", "status", "assignee", "updated_date"):
                value = job.get(key)
                if value is not None:
                    job_elem.set(key, str(value))

    def _deserialize_jobs(self, task_elem: ET.Element) -> List[dict]:
        jobs: List[dict] = []
        for job_elem in task_elem.findall("job"):
            job = {
                "id": job_elem.get("id"),
                "state": job_elem.get("state"),
                "stage": job_elem.get("stage"),
                "status": job_elem.get("status"),
                "assignee": job_elem.get("assignee"),
                "updated_date": job_elem.get("updated_date"),
            }
            jobs.append(job)

        jobs.sort(key=lambda job: (job.get("id") or ""))
        return jobs
