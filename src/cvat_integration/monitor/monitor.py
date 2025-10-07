import logging
import threading
import time
from typing import Optional

from src.cvat_integration.api_client.client import CVATClient
from src.cvat_integration.config.settings import CVAT_ORGANIZATION
from src.cvat_integration.statistics.statistics_service import StatisticsService
from src.cvat_integration.storage.xml_storage import XMLStorage


logger = logging.getLogger("uvicorn.error").getChild("cvat.monitor")


class MonitorService:
    def __init__(self):
        self.client = CVATClient()
        self.storage = XMLStorage()
        self.statistics = StatisticsService()
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._poll_thread: Optional[threading.Thread] = None
        self._interval_seconds: int
        if CVAT_ORGANIZATION:
            self.set_organization(CVAT_ORGANIZATION)

    def set_organization(self, org_slug: Optional[str]) -> None:
        self.client.set_organization(org_slug)
        self.statistics.set_organization(org_slug)

    def check_and_update_tasks(self, *, non_blocking: bool = False):
        """Synchronize CVAT task states with the local XML storage.

        Args:
            non_blocking: If ``True``, skip the run when another update is in
                progress.
        """
        acquired = self._lock.acquire(blocking=not non_blocking)
        if not acquired:
            logger.debug("Monitor poll skipped: another update in progress")
            return

        changes_applied = False
        try:
            try:
                tasks = self.client.get_tasks()
                for task in tasks:
                    task_id = task["id"]
                    status = task["status"]
                    progress = task.get("progress", 0)
                    assignee = task.get("assignee") or {}
                    annotator = (
                        assignee.get("username") if isinstance(assignee, dict) else None
                    )
                    if not annotator:
                        annotator = "unknown"

                    job_details = self.client.get_jobs_for_task(task_id)
                    jobs = self._extract_jobs(job_details)

                    prev_task = self.storage.get_task(task_id)
                    prev_jobs = prev_task.get("jobs", []) if prev_task else []
                    if (
                        not prev_task
                        or prev_task["status"] != status
                        or prev_task["progress"] != str(progress)
                        or prev_jobs != jobs
                    ):
                        self.storage.update_task(
                            task_id,
                            status,
                            progress,
                            annotator,
                            jobs=jobs,
                        )
                        logger.info(
                            "Updated task %s: status=%s, progress=%s, jobs=%s",
                            task_id,
                            status,
                            progress,
                            self._format_job_states(jobs),
                        )
                        changes_applied = True
                        try:
                            self.statistics.process_task(task, jobs)
                        except Exception:
                            logger.exception(
                                "Failed to build report for task %s",
                                task_id,
                            )
            except Exception:
                logger.exception("Error in monitoring")
        finally:
            self._lock.release()
            if not changes_applied:
                logger.info("Monitor poll completed: no changes detected")

    def start_background_updates(self, interval_seconds: int = 60) -> None:
        """Start a background thread that periodically syncs tasks.

        Args:
            interval_seconds: Polling interval in seconds. Defaults to ``60``.
        """

        interval_seconds = max(1, int(interval_seconds))

        if self._poll_thread and self._poll_thread.is_alive():
            # Поток уже запущен, просто обновляем интервал
            self._interval_seconds = interval_seconds
            logger.info(
                "Monitor polling thread already running, interval updated to %ss",
                interval_seconds,
            )
            return

        self._interval_seconds = interval_seconds
        self._stop_event.clear()
        logger.info("Starting monitor polling thread (interval=%ss)", interval_seconds)
        self._poll_thread = threading.Thread(
            target=self._polling_loop,
            name="cvat-monitor",
            daemon=True,
        )
        self._poll_thread.start()

    def stop_background_updates(self) -> None:
        """Stop the background polling thread if it is currently running."""

        self._stop_event.set()
        if self._poll_thread and self._poll_thread.is_alive():
            self._poll_thread.join(timeout=5)
        self._poll_thread = None

    def _polling_loop(self) -> None:
        logger.info(
            "Monitor polling thread started (interval=%ss)", self._interval_seconds
        )
        # Первое обновление выполним сразу
        self.check_and_update_tasks(non_blocking=True)

        while not self._stop_event.wait(self._interval_seconds):
            logger.debug("Monitor poll tick")
            self.check_and_update_tasks(non_blocking=True)

        logger.info("Monitor polling thread stopped")

    def _extract_jobs(self, job_details):
        jobs = []
        for job in job_details:
            raw_assignee = job.get("assignee") or {}
            assignee = (
                raw_assignee.get("username") if isinstance(raw_assignee, dict) else None
            )
            if not assignee:
                assignee = "unknown"

            jobs.append(
                {
                    "id": str(job.get("id", "")),
                    "stage": job.get("stage"),
                    "state": job.get("state"),
                    "status": job.get("status"),
                    "assignee": assignee,
                    "updated_date": job.get("updated_date"),
                }
            )

        jobs.sort(key=lambda job: job.get("id") or "")
        return jobs

    def _format_job_states(self, jobs):
        if not jobs:
            return "no-jobs"
        return ", ".join(
            f"{job.get('id')}:{job.get('state')}@{job.get('stage')}" for job in jobs
        )


if __name__ == "__main__":
    monitor = MonitorService()
    try:
        monitor.start_background_updates()
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        monitor.stop_background_updates()
