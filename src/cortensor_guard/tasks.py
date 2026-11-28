"""Task fixtures and loading."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .models import TaskSpec

DEFAULT_TASKS_DIR = Path(__file__).resolve().parents[2] / "tasks"


def tasks_dir() -> Path:
    override = os.environ.get("GUARD_TASKS_DIR", "").strip()
    return Path(override) if override else DEFAULT_TASKS_DIR


def load_tasks(directory: Path | None = None) -> dict[str, TaskSpec]:
    root = directory or tasks_dir()
    if not root.exists():
        raise FileNotFoundError(f"tasks directory not found: {root}")
    tasks: dict[str, TaskSpec] = {}
    for path in sorted(root.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        task = TaskSpec(**payload)
        if task.id in tasks:
            raise ValueError(f"duplicate task id {task.id!r} in {path}")
        tasks[task.id] = task
    if not tasks:
        raise ValueError(f"no task fixtures in {root}")
    return tasks


def load_task(task_id: str, directory: Path | None = None) -> TaskSpec:
    tasks = load_tasks(directory)
    try:
        return tasks[task_id]
    except KeyError as exc:
        available = ", ".join(sorted(tasks))
        raise KeyError(f"unknown task {task_id!r}; available: {available}") from exc
