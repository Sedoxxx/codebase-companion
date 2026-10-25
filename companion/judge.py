"""LLM judge: scores an answer against the task checklist (RepoProbe-style fact decomposition).

The judge sees the ticket, the checklist facts, the answer and the code behind the
answer's citations, so it can check whether claims are supported by what is cited.
Its scores are an aid, not ground truth: see the manual spot check in docs/M2.md.
"""

import json

from .citations import parse_citations
from .config import Settings
from .llm import call_model

MAX_CITED = 12
MAX_LINES_PER_CITE = 40

JUDGE_SYSTEM = """\
You grade answers of a code-investigation assistant. You get a developer ticket,
a checklist of facts that a good answer must contain (written by the task authors
from the source code), the assistant's answer, and the source lines the answer cites.

Grade strictly and independently of writing style:
1. For each checklist item: covered=true only if the answer states the core point of
   the fact correctly (paraphrase is fine; a citation alone without the fact is not
   enough). Incidental details such as exact type names in the fact are not required
   when the behavior is described correctly.
2. recommendation (0-2): 0 = missing when needed, too vague to act on, or contradicts
   the code; 1 = plausible location but misses an important dependency or part of the
   requirement; 2 = concrete locations, explains their role, covers essential
   dependencies and states remaining uncertainty. If the correct conclusion is that
   no code change is needed, a clear explanation of that counts as 2.
3. critical_error=true if the answer would materially mislead a developer (wrong
   execution path, wrong component, a claim that contradicts the code).
4. Count substantial claims about the code (claims_total) and how many of them are
   not supported by the cited lines shown to you (claims_unsupported). A claim with no
   citation counts as unsupported.
Return only the JSON object."""

JUDGE_FORMAT = {
    "type": "json_schema",
    "name": "judgment",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"id": {"type": "string"}, "covered": {"type": "boolean"},
                                   "note": {"type": "string"}},
                    "required": ["id", "covered", "note"],
                    "additionalProperties": False,
                },
            },
            "recommendation": {"type": "integer", "enum": [0, 1, 2]},
            "critical_error": {"type": "boolean"},
            "claims_total": {"type": "integer"},
            "claims_unsupported": {"type": "integer"},
            "comment": {"type": "string"},
        },
        "required": ["items", "recommendation", "critical_error", "claims_total", "claims_unsupported", "comment"],
        "additionalProperties": False,
    },
}


def _cited_code(answer: str, snapshot) -> str:
    blocks = []
    for c in parse_citations(answer)[:MAX_CITED]:
        ok, why = snapshot.check_ref(c.path, c.start, c.end)
        if not ok:
            blocks.append(f"--- {c} : INVALID ({why})")
            continue
        lines = snapshot.lines(c.path)
        end = min(c.end, c.start + MAX_LINES_PER_CITE - 1)
        body = "\n".join(f"{i:>5}| {lines[i - 1]}" for i in range(c.start, end + 1))
        cut = " (cut)" if end < c.end else ""
        blocks.append(f"--- {c}{cut}\n{body}")
    return "\n\n".join(blocks) if blocks else "(the answer has no citations)"


def judge_answer(task: dict, answer: str, snapshot, settings: Settings) -> dict:
    checklist = "\n".join(
        f"- [{i['id']}] {i['fact']}" + (f"  (gold location: {i['span'][0]}:{i['span'][1]}-{i['span'][2]})"
                                         if i.get("span") else "")
        for i in task["checklist"])
    prompt = (f"Ticket:\n{task['ticket']}\n\n"
              + (f"Clarification given to the assistant if it asked: {task['clarification']}\n\n"
                 if task.get("clarification") else "")
              + f"Checklist:\n{checklist}\n\nAnswer to grade:\n<<<\n{answer or '(empty answer)'}\n>>>\n\n"
              f"Cited source lines:\n{_cited_code(answer, snapshot)}")
    resp = call_model(settings, JUDGE_SYSTEM, [{"role": "user", "content": prompt}],
                      model=settings.judge_model, text_format=JUDGE_FORMAT)
    data = json.loads(resp.text)
    ids = {i["id"] for i in task["checklist"]}
    covered = [x for x in data["items"] if x["id"] in ids]
    data["coverage"] = sum(x["covered"] for x in covered) / len(ids)
    total = max(data["claims_total"], 0)
    data["grounded_claim_precision"] = (total - min(data["claims_unsupported"], total)) / total if total else 0.0
    data["judge_cost_usd"] = round(resp.cost_usd, 6)
    data["judge_model"] = settings.judge_model
    return data
