import csv
import importlib.util
import json
import shutil

import pytest

from companion.config import ROOT

spec = importlib.util.spec_from_file_location("human_review", ROOT / "scripts" / "human_review.py")
human_review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(human_review)


def _copy_m2(tmp_path):
    out = tmp_path / "m2"
    out.mkdir()
    for name in ("config.json", "runs.jsonl", "judgments.jsonl"):
        shutil.copy(ROOT / "results" / "m2-eval" / name, out / name)
    return out


def _fill(review, flip_first=False):
    key = json.loads((review / "key.json").read_text(encoding="utf-8"))
    judged = {}
    for line in (review.parent / "judgments.jsonl").read_text(encoding="utf-8").splitlines():
        j = json.loads(line)
        judged[(j["system"], j["task_id"], j["run"])] = j
    with (review / "items.csv").open(encoding="utf-8") as f:
        items = list(csv.DictReader(f))
    for n, row in enumerate(items):
        k = key[row["sample_id"]]
        verdict = {i["id"]: i["covered"] for i in judged[(k["system"], k["task_id"], k["run"])]["items"]}
        covered = verdict[row["item"]] != (flip_first and n == 0)
        row["covered"] = "yes" if covered else "no"
    with (review / "items.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(items[0]))
        w.writeheader()
        w.writerows(items)
    with (review / "answers.csv").open(encoding="utf-8") as f:
        answers = list(csv.DictReader(f))
    for a in answers:
        k = key[a["sample_id"]]
        j = judged[(k["system"], k["task_id"], k["run"])]
        a["critical_error"] = "yes" if j["critical_error"] else "no"
        a["recommendation"] = str(j["recommendation"])
    with (review / "answers.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(answers[0]))
        w.writeheader()
        w.writerows(answers)


def test_sample_is_blind_and_stratified(tmp_path):
    out = _copy_m2(tmp_path)
    review = human_review.sample(out, per_system=2, seed=1)
    key = json.loads((review / "key.json").read_text(encoding="utf-8"))
    assert len(key) == 6
    assert sorted(v["system"] for v in key.values()) == ["agent", "agent", "closed_book", "closed_book",
                                                       "retrieval", "retrieval"]
    sheet = (review / "sheet.md").read_text(encoding="utf-8")
    assert "closed_book" not in sheet and "retrieval" not in sheet and "covered" not in sheet
    with pytest.raises(FileExistsError):
        human_review.sample(out, per_system=2, seed=1)


def test_agreement_matches_identical_and_flipped_labels(tmp_path):
    out = _copy_m2(tmp_path)
    review = human_review.sample(out, per_system=2, seed=1)
    _fill(review)
    text = human_review.agreement(out)
    result = json.loads((review / "agreement.json").read_text(encoding="utf-8"))
    assert result["item_agreement"] == 1 and result["pass_agreement"] == 1
    assert "Item disagreements" not in text
    _fill(review, flip_first=True)
    human_review.agreement(out)
    result = json.loads((review / "agreement.json").read_text(encoding="utf-8"))
    assert result["n_items"] - 1 == round(result["item_agreement"] * result["n_items"])


def test_kappa():
    assert human_review._kappa([(True, True), (False, False)]) == 1
    assert human_review._kappa([(True, False), (False, True)]) == -1
    assert human_review._kappa([(True, True)]) is None
