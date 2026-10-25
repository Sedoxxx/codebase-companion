"""Side check for the closed-book baseline: are its citations wrong only because of the path
prefix (it cites `requests/sessions.py` instead of `src/requests/sessions.py`), or are the
line numbers wrong too? We add the missing `src/` prefix and re-check against the gold spans.

usage: python scripts/closed_book_paths.py results/m2-eval
"""

import json
import sys
from pathlib import Path

from companion.citations import parse_citations
from companion.metrics import TOLERANCE, _overlaps
from companion.tasks import load_tasks
from companion.tools import Snapshot


def main(out: Path) -> None:
    tasks = {t["id"]: t for t in load_tasks("eval")}
    snaps = {name: Snapshot.load(name) for name in ("requests", "flask")}
    n_cites = n_fixed_valid = 0
    loc_hits = runs = 0
    for line in (out / "runs.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r["system"] != "closed_book" or r.get("error"):
            continue
        runs += 1
        task, snap = tasks[r["task_id"]], snaps[r["repo"]]
        fixed = []
        for c in parse_citations(r["answer"]):
            n_cites += 1
            path = c.path if c.path.startswith(("src/", "tests/")) else f"src/{c.path}"
            if snap.check_ref(path, c.start, c.end)[0]:
                n_fixed_valid += 1
                fixed.append((path, c.start, c.end))
        items = [i for i in task["checklist"] if i.get("span")]
        hit = [i for i in items if any(_overlaps(p, s, e, i["span"], TOLERANCE) for p, s, e in fixed)]
        loc_hits += any(i.get("primary") for i in hit)
    print(f"closed-book runs: {runs}, citations: {n_cites}")
    print(f"valid after adding src/ prefix: {n_fixed_valid} ({n_fixed_valid / max(n_cites, 1):.0%})")
    print(f"runs whose fixed citations hit a primary gold span: {loc_hits}/{runs}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "results/m2-eval"))
