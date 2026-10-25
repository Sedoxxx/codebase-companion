from companion.tasks import load_tasks


def test_eval_sample_is_frozen_and_resolvable():
    tasks = load_tasks("eval")
    assert len(tasks) >= 20
    assert len({t["id"] for t in tasks}) == len(tasks)
    for t in tasks:
        assert any(i.get("primary") for i in t["checklist"]), t["id"]
        for i in t["checklist"]:
            if i["span"]:
                path, start, end = i["span"]
                assert 1 <= start <= end
