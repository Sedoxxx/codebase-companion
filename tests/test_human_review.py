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


def test_named_review_uses_its_own_labels_without_changing_human_files(tmp_path):
    out = _copy_m2(tmp_path)
    review = human_review.sample(out, per_system=1, seed=1)
    _fill(review)
    for name in ['items', 'answers']:
        shutil.copy(review / f'{name}.csv', review / f'{name}.validator.csv')
        (review / f'{name}.csv').write_text('user work must stay untouched')
    text = human_review.agreement(out, 'validator')
    assert 'coverage validator / judge' in text
    assert 'coverage human / judge' not in text
    assert json.loads((review / 'agreement.validator.json').read_text())['label_set'] == 'validator'
    assert (review / 'items.csv').read_text() == 'user work must stay untouched'
    assert (review / 'answers.csv').read_text() == 'user work must stay untouched'


@pytest.mark.parametrize('file,mutation', [
    ('items.csv', 'missing'), ('items.csv', 'duplicate'),
    ('answers.csv', 'missing'), ('answers.csv', 'duplicate'),
])
def test_agreement_rejects_incomplete_or_duplicate_samples(tmp_path, file, mutation):
    out = _copy_m2(tmp_path)
    review = human_review.sample(out, per_system=1, seed=1)
    _fill(review)
    path = review / file
    rows = human_review._read_csv(path)
    rows = rows[1:] if mutation == 'missing' else rows + [rows[0]]
    human_review._save_csv(path, rows)
    with pytest.raises(SystemExit, match='exactly one row'):
        human_review.agreement(out)
    assert not (review / 'agreement.json').exists()


def test_agreement_rejects_changed_attempt(tmp_path):
    out = _copy_m2(tmp_path)
    review = human_review.sample(out, per_system=1, seed=1)
    _fill(review)
    key = json.loads((review / 'key.json').read_text())
    next(iter(key.values()))['attempt_id'] = 'different-answer'
    (review / 'key.json').write_text(json.dumps(key))
    with pytest.raises(SystemExit, match='sampled attempt changed'):
        human_review.agreement(out)


def test_review_pauses_and_resumes_without_unblinding(tmp_path, monkeypatch, capsys):
    out = _copy_m2(tmp_path)
    review = human_review.sample(out, per_system=1, seed=1)
    # Guided entry must function with no access to judgments or the sample key.
    (review / 'key.json').unlink()
    (out / 'judgments.jsonl').unlink()
    answers = iter(['invalid', 'yes', 'q'])
    monkeypatch.setattr('builtins.input', lambda _: next(answers))
    human_review.review(out)
    labels = human_review._read_csv(review / 'items.csv')
    assert labels[0]['covered'] == 'yes' and labels[1]['covered'] == ''
    assert 'Paused' in capsys.readouterr().out
    # Resume skips the first label, keeps it, and completes the remaining entries.
    # Each answer also has two questions; interleave using the CSV sample order.
    values = []
    for answer in human_review._read_csv(review / 'answers.csv'):
        values += ['no' for item in labels
                   if item['sample_id'] == answer['sample_id'] and not item['covered']]
        values += ['no', '2']
    answers = iter(values)
    human_review.review(out)
    assert human_review._read_csv(review / 'items.csv')[0]['covered'] == 'yes'
    assert all(a['recommendation'] == '2' for a in human_review._read_csv(review / 'answers.csv'))
    assert 'entries complete' in capsys.readouterr().out


def test_sample_never_overwrites_existing_packet(tmp_path):
    out = _copy_m2(tmp_path)
    review = human_review.sample(out, per_system=1, seed=1)
    original = {p.name: p.read_bytes() for p in review.iterdir()}
    with pytest.raises(FileExistsError):
        human_review.sample(out, per_system=2, seed=999)
    assert original == {p.name: p.read_bytes() for p in review.iterdir()}
