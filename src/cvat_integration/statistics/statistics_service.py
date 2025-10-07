import json
import logging
import os
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse

from src.cvat_integration.api_client.client import CVATClient
from src.cvat_integration.config.settings import (
    CVAT_EXPORT_FORMAT,
    CVAT_ORGANIZATION,
    CVAT_URL,
    DOWNLOAD_DIR,
    REPORTS_DIR,
)


logger = logging.getLogger("uvicorn.error").getChild("cvat.statistics")


class StatisticsService:
    """Generate reports for CVAT tasks that passed acceptance."""

    def __init__(self):
        self.client = CVATClient()
        self.organization: Optional[str] = None
        os.makedirs(DOWNLOAD_DIR, exist_ok=True)
        os.makedirs(REPORTS_DIR, exist_ok=True)

        if CVAT_ORGANIZATION:
            self.set_organization(CVAT_ORGANIZATION)

    def set_organization(self, org_slug: Optional[str]) -> None:
        self.organization = org_slug
        self.client.set_organization(org_slug)

    def process_task(
        self, task_summary: Dict[str, Any], jobs: Iterable[Dict[str, Any]]
    ):
        """Build or remove reports depending on the task acceptance state.

        Args:
            task_summary: Task metadata retrieved from CVAT polling.
            jobs: Job payloads associated with the task.
        """
        task_id = int(task_summary["id"])
        if task_summary.get("status") != "completed":
            self.remove_report(task_id)
            return

        acceptance_job = self._select_acceptance_job(jobs)
        if acceptance_job is None:
            self.remove_report(task_id)
            return

        task_details = self.client.get_task_status(task_id)

        zip_path = self._download_dataset(task_id)
        extract_dir = self._extract_dataset(task_id, zip_path)
        stats = self._collect_statistics(extract_dir)
        filtered_stats = self._filter_stats(stats)
        report_content = self._render_markdown(
            task_details, acceptance_job, filtered_stats
        )
        self._write_report(
            task_id, report_content, task_details, acceptance_job, filtered_stats
        )

    def _is_task_ready(
        self, task_summary: Dict[str, Any], jobs: Iterable[Dict[str, Any]]
    ) -> bool:
        if task_summary.get("status") != "completed":
            return False

        return self._select_acceptance_job(jobs) is not None

    def _select_acceptance_job(
        self, jobs: Iterable[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        for job in jobs:
            if (
                job.get("stage") == "acceptance"
                and job.get("status") == "completed"
                and job.get("state") == "completed"
            ):
                return job
        return None

    def _download_dataset(self, task_id: int) -> Path:
        zip_path = Path(DOWNLOAD_DIR) / f"task_{task_id}_data.zip"
        data = self.client.download_task_data(task_id, format=CVAT_EXPORT_FORMAT)
        zip_path.write_bytes(data)
        return zip_path

    def _extract_dataset(self, task_id: int, zip_path: Path) -> Path:
        extract_dir = Path(DOWNLOAD_DIR) / f"task_{task_id}"
        if extract_dir.exists():
            shutil.rmtree(extract_dir)
        extract_dir.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(zip_path, "r") as archive:
            archive.extractall(extract_dir)

        return extract_dir

    def _collect_statistics(self, dataset_dir: Path) -> Dict[str, Dict[str, int]]:
        annotations_dir = dataset_dir / "annotations"
        if not annotations_dir.exists():
            raise FileNotFoundError(
                f"Annotation directory not found in extracted dataset: {annotations_dir}"
            )

        json_files = sorted(annotations_dir.glob("*.json"))
        if not json_files:
            raise FileNotFoundError(
                f"No annotation JSON files found in {annotations_dir}"
            )

        with json_files[0].open("r", encoding="utf-8") as fp:
            data = json.load(fp)

        categories = {
            category["id"]: category.get("name", str(category["id"]))
            for category in data.get("categories", [])
        }

        stats: Dict[str, Dict[str, int]] = {
            name: {"pixels": 0, "instances": 0} for name in categories.values()
        }

        for annotation in data.get("annotations", []):
            category_id = annotation.get("category_id")
            class_name = categories.get(category_id, f"category_{category_id}")

            if class_name not in stats:
                stats[class_name] = {"pixels": 0, "instances": 0}

            stats[class_name]["instances"] += 1
            area = annotation.get("area")
            if area:
                stats[class_name]["pixels"] += int(round(area))

        return stats

    def _render_markdown(
        self,
        task_details: Dict[str, Any],
        job: Dict[str, Any],
        stats: Dict[str, Dict[str, int]],
        *,
        heading_level: int = 1,
    ) -> str:
        task_id = task_details.get("id")
        task_name = task_details.get("name", f"Task {task_id}")
        task_url = f"{CVAT_URL.rstrip('/')}/tasks/{task_id}"

        created_date = task_details.get("created_date", "-")
        completed_date = job.get("updated_date") or task_details.get(
            "updated_date", "-"
        )
        assignee = job.get("assignee") or task_details.get("assignee", {}).get(
            "username", "unknown"
        )

        heading = "#" * heading_level
        stats_heading = "#" * min(6, heading_level + 1)
        lines = [
            f"{heading} Task {task_id} — {task_name}",
            "",
            f"- **CVAT Task:** [{task_name}]({task_url})",
            f"- **Task ID:** {task_id}",
            f"- **Created:** {created_date}",
            f"- **Completed:** {completed_date}",
            f"- **Assignee:** {assignee}",
            "",
            f"{stats_heading} Class statistics",
            "",
            "| Class | Pixels | Instances |",
            "| --- | ---: | ---: |",
        ]

        if stats:
            for class_name in sorted(stats.keys()):
                pixels = stats[class_name]["pixels"]
                instances = stats[class_name]["instances"]
                lines.append(f"| {class_name} | {pixels} | {instances} |")
        else:
            lines.append("| _No annotations_ | 0 | 0 |")

        return "\n".join(lines) + "\n"

    def _write_report(
        self,
        task_id: int,
        content: str,
        task_details: Dict[str, Any],
        job: Dict[str, Any],
        stats: Dict[str, Dict[str, int]],
    ) -> None:
        report_dir = Path(REPORTS_DIR)
        report_path = report_dir / f"task_{task_id}_report.md"
        report_path.write_text(content, encoding="utf-8")
        summary = self._build_summary(task_details, job, stats)
        summary_path = report_dir / f"task_{task_id}_summary.json"
        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        self._update_overview_index()

    def remove_report(self, task_id: int) -> None:
        report_dir = Path(REPORTS_DIR)
        report_path = report_dir / f"task_{task_id}_report.md"
        summary_path = report_dir / f"task_{task_id}_summary.json"
        if report_path.exists():
            report_path.unlink()
        if summary_path.exists():
            summary_path.unlink()
        self._update_overview_index()
        logger.info("Removed report for task %s (no acceptance job)", task_id)

    def _update_overview_index(self) -> None:
        report_dir = Path(REPORTS_DIR)
        overview_path = report_dir / "README.md"

        summary_files = sorted(
            report_dir.glob("task_*_summary.json"),
            key=lambda path: int(path.stem.split("_")[1]),
            reverse=True,
        )

        header = [
            "# CVAT datasets report",
            "",
            f"_Generated on {datetime.utcnow().isoformat()}Z_",
            "",
        ]

        if not summary_files:
            header.append("_No completed tasks with acceptance reports yet._")
            overview_path.write_text("\n".join(header) + "\n", encoding="utf-8")
            excel_path = self._get_excel_path()
            if excel_path.exists():
                excel_path.unlink()
            return

        header.extend(
            [
                "| Task | Class | Pixels | Instances | Completed | Assignee |",
                "| --- | --- | ---: | ---: | --- | --- |",
            ]
        )

        summaries: List[Dict[str, Any]] = []
        for summary_file in summary_files:
            try:
                summary = json.loads(summary_file.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as err:
                logger.warning("Failed to read summary %s: %s", summary_file.name, err)
                continue

            summaries.append(summary)
            task_display = summary.get("task_display") or summary.get("task_name")
            task_url = summary.get("task_url")
            if task_url:
                task_cell = f"[{task_display}]({task_url})"
            else:
                task_cell = task_display or str(summary.get("task_id"))

            completed = summary.get("completed") or "-"
            assignee = summary.get("assignee") or "unknown"
            stats = summary.get("stats", {}) or {}

            if not stats:
                header.append(
                    f"| {task_cell} | _No annotations_ | 0 | 0 | {completed} | {assignee} |"
                )
                continue

            first_row = True
            for class_name in sorted(stats.keys()):
                pixels = stats[class_name].get("pixels", 0)
                instances = stats[class_name].get("instances", 0)
                if first_row:
                    header.append(
                        f"| {task_cell} | {class_name} | {pixels} | {instances} | {completed} | {assignee} |"
                    )
                    first_row = False
                else:
                    header.append(f"|  | {class_name} | {pixels} | {instances} |  |  |")

        overview_path.write_text("\n".join(header) + "\n", encoding="utf-8")
        self._export_excel(summaries)

    def _build_summary(
        self,
        task_details: Dict[str, Any],
        job: Dict[str, Any],
        stats: Dict[str, Dict[str, int]],
    ) -> Dict[str, Any]:
        task_id = task_details.get("id")
        task_name = task_details.get("name", f"Task {task_id}")
        task_url = f"{CVAT_URL.rstrip('/')}/tasks/{task_id}" if task_id else None
        assignee = job.get("assignee") or task_details.get("assignee", {}).get(
            "username", "unknown"
        )
        return {
            "task_id": task_id,
            "task_name": task_name,
            "task_display": f"Task {task_id} — {task_name}",
            "task_url": task_url,
            "created": self._as_iso_datetime(task_details.get("created_date")),
            "completed": self._as_iso_datetime(
                job.get("updated_date") or task_details.get("updated_date")
            ),
            "assignee": assignee,
            "job_id": job.get("id"),
            "job_stage": job.get("stage"),
            "job_state": job.get("state"),
            "job_status": job.get("status"),
            "stats": stats,
        }

    @staticmethod
    def _as_iso_datetime(value: Any) -> Optional[str]:
        if value is None:
            return None

        if isinstance(value, str):
            return value

        if isinstance(value, datetime):
            return value.isoformat()

        return str(value)

    @staticmethod
    def _filter_stats(stats: Dict[str, Dict[str, int]]) -> Dict[str, Dict[str, int]]:
        filtered: Dict[str, Dict[str, int]] = {}
        for class_name, values in stats.items():
            pixels = values.get("pixels", 0)
            instances = values.get("instances", 0)
            if pixels or instances:
                filtered[class_name] = {
                    "pixels": pixels,
                    "instances": instances,
                }
        return filtered

    def _export_excel(self, summaries: List[Dict[str, Any]]) -> None:
        try:
            from openpyxl import Workbook  # type: ignore[import-not-found]
            from openpyxl.styles import Alignment, Font, PatternFill  # type: ignore[import-not-found]
            from openpyxl.utils import get_column_letter  # type: ignore[import-not-found]
        except ImportError as exc:
            logger.warning("Skipping Excel export (openpyxl missing): %s", exc)
            return

        excel_path = self._get_excel_path()
        if not summaries:
            if excel_path.exists():
                excel_path.unlink()
            return

        workbook: Any = Workbook()
        worksheet: Any = workbook.active
        worksheet.title = "Отчёт"

        headers = [
            "Где",
            "Кто",
            "Что",
            "Когда начал",
            "Статус",
            "Когда закончил",
            "Ссылка",
            "Стоимость",
            "Описание",
        ]
        column_widths = [18, 18, 42, 18, 16, 20, 50, 14, 30]

        worksheet.append(headers)

        header_fill = PatternFill("solid", fgColor="93c47d")
        header_font = Font(bold=True)
        header_alignment = Alignment(horizontal="left", vertical="center")
        row_alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

        for index, (header, width) in enumerate(zip(headers, column_widths), start=1):
            worksheet.column_dimensions[get_column_letter(index)].width = width
            cell = worksheet.cell(row=1, column=index)
            cell.value = header
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_alignment

        base_location = self._extract_location(CVAT_URL)

        for summary in summaries:
            location = (
                self._extract_location(summary.get("task_url")) or base_location or ""
            )
            assignee = summary.get("assignee") or "—"
            task_name = summary.get("task_name") or summary.get("task_display") or "—"
            created = self._format_excel_date(summary.get("created"))
            completed = self._format_excel_date(summary.get("completed"))
            status_label = self._map_job_state(summary.get("job_state"))
            if status_label == "-" and summary.get("completed"):
                status_label = "Готово"
            task_url = summary.get("task_url") or ""

            worksheet.append(
                [
                    location,
                    assignee,
                    task_name,
                    created,
                    status_label,
                    completed,
                    task_url,
                    None,
                    None,
                ]
            )

            row_index = worksheet.max_row
            for column_index in range(1, len(headers) + 1):
                worksheet.cell(
                    row=row_index, column=column_index
                ).alignment = row_alignment

        worksheet.freeze_panes = "A2"
        workbook.save(excel_path)

    @staticmethod
    def _get_excel_path() -> Path:
        return Path(REPORTS_DIR) / "tasks_overview.xlsx"

    @staticmethod
    def _format_excel_date(value: Optional[str]) -> str:
        if not value:
            return "-"

        try:
            normalized = value.replace("Z", "+00:00")
            parsed = datetime.fromisoformat(normalized)
        except (ValueError, TypeError):
            return str(value)

        return parsed.date().isoformat()

    @staticmethod
    def _map_job_state(job_state: Optional[str]) -> str:
        if not job_state:
            return "-"

        mapping = {
            "completed": "Готово",
            "in progress": "В работе",
            "validation": "Надо проверить",
            "new": "Открыт",
        }
        normalized = job_state.lower()
        return mapping.get(normalized, job_state)

    @staticmethod
    def _extract_location(url: Optional[str]) -> Optional[str]:
        if not url:
            return None

        parsed = urlparse(url)
        if parsed.netloc:
            return parsed.netloc.split(":")[0]
        if parsed.path:
            return parsed.path.split("/")[0]
        return url
