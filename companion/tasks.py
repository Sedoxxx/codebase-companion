"""Loading eval tasks and resolving checklist symbols to line spans in the frozen snapshots."""

import ast
import json
from functools import lru_cache
from pathlib import Path

from .config import TASK_DIR
from .tools import Snapshot


@lru_cache(maxsize=None)
def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _find(body: list, name: str):
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
            return node
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return node
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name:
            return node
    return None


def resolve_symbol(snapshot: Snapshot, symbol: str) -> tuple[str, int, int]:
    """'src/x.py::Class.method' -> ('src/x.py', first_line, last_line), decorators included."""
    path, qualname = symbol.split("::")
    node = _parse(snapshot.resolve(path))
    for part in qualname.split("."):
        node = _find(node.body, part)
        if node is None:
            raise ValueError(f"symbol not found: {symbol}")
    start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
    return path, start, node.end_lineno


def load_tasks(name: str = "eval") -> list[dict]:
    """Load data/tasks/<name>_tasks.json and add a resolved `span` to each checklist item."""
    tasks = json.loads((TASK_DIR / f"{name}_tasks.json").read_text(encoding="utf-8"))
    snaps = {}
    for task in tasks:
        snap = snaps.setdefault(task["repo"], Snapshot.load(task["repo"]))
        for item in task["checklist"]:
            if item.get("symbol"):
                item["span"] = list(resolve_symbol(snap, item["symbol"]))
            elif item.get("lines"):
                item["span"] = [item["path"], *item["lines"]]
            else:
                item["span"] = None
    return tasks


def get_task(task_id: str) -> dict:
    for name in ("eval", "dev"):
        for task in load_tasks(name):
            if task["id"] == task_id:
                return task
    raise KeyError(f"unknown task id {task_id!r}")
