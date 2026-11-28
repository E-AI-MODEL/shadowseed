"""Independent, same-history review of the repeat-surfacing threshold."""

from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

Candidate = tuple[float, str, str]


@dataclass(frozen=True)
class ReviewCase:
    conversation_id: str
    turn_index: int
    question: str
    turn: dict[str, Any]
    history: tuple[tuple[str, str], ...]
    group: str
    candidate_id: str
    with_candidate: tuple[str, ...]
    without_candidate: tuple[str, ...]

    @property
    def digest(self) -> str:
        return self.hash_for("sample")

    def hash_for(self, purpose: str) -> str:
        key = (purpose, self.conversation_id, self.turn_index, self.group, self.candidate_id)
        return sha256(json.dumps(key).encode()).hexdigest()


def record_cases(
    pending: list[ReviewCase],
    *,
    conversation_id: str,
    turn_index: int,
    turn: dict[str, Any],
    history: list[tuple[str, str]],
    selected: list[Candidate],
    undamped: list[Candidate],
    decision_by_id: dict[str, dict[str, Any]],
) -> None:
    """Keep at most one candidate per turn and group, before seeing any scores."""
    choices = {
        "withheld": (
            next((row for row in undamped if decision_by_id[row[1]]["reason"]
                  == "repeat_margin"), None),
            undamped,
        ),
        "admitted": (selected[0] if selected else None, selected),
    }
    for group, (candidate, context) in choices.items():
        if candidate is None:
            continue
        pending.append(ReviewCase(
            conversation_id, turn_index, turn["question"], dict(turn), tuple(history),
            group, candidate[1], tuple(row[2] for row in context),
            tuple(row[2] for row in context if row[1] != candidate[1]),
        ))


def write_review(
    output: Path, pending: list[ReviewCase], limit: int, model: Any, build_chat_prompt: Any,
) -> dict[str, Any]:
    counts = {group: sum(c.group == group for c in pending)
              for group in ("withheld", "admitted")}
    sample = [case for group in counts for case in
              sorted((c for c in pending if c.group == group), key=lambda c: c.digest)[:limit]]
    items = []
    key = []
    assignment = sorted(sample, key=lambda c: c.hash_for("assignment"))
    with_first = {case.digest for case in assignment[::2]}
    for case in sorted(sample, key=lambda c: c.hash_for("review-order")):
        rid = f"threshold_{case.hash_for('review-id')[:20]}"
        labels = {"baseline": "without_candidate", "ssl": "with_candidate"}
        first, second = ("ssl", "baseline") if case.digest in with_first else ("baseline", "ssl")
        answers = {}
        for arm in (first, second):
            seeds = list(getattr(case, labels[arm]))
            answers[arm] = model.generate(
                build_chat_prompt(list(case.history), case.question, seeds),
                case.turn, "ssl" if seeds else "baseline", seeds,
            )
        items.append({
            "review_id": rid,
            "question": case.question,
            "history": [{"question": q, "answer": a} for q, a in case.history],
            "option_a": answers[first],
            "option_b": answers[second],
            "reviewer_instruction": (
                "Beoordeel elk antwoord apart. Noteer of het een onderbouwde, nuttige "
                "invalshoek toevoegt en of het afdwaalt of de vraag onnodig vernauwt. "
                "Kies daarna A, B, gelijk of onzeker."
            ),
            "scores_to_fill": {
                "a_useful": None, "b_useful": None, "a_hindrance": None,
                "b_hindrance": None, "better_answer": None, "notes": "",
            },
        })
        key.append({
            "review_id": rid, "conversation_id": case.conversation_id,
            "turn": case.turn_index, "group": case.group, "candidate_id": case.candidate_id,
            "a": labels[first], "b": labels[second],
        })
    # The existing session artifact is not blind. Share only this new blind sidecar.
    stem = output.with_suffix("")
    blind_path = stem.with_name(f"{stem.name}.threshold-review.blind.json")
    key_path = stem.with_name(f"{stem.name}.threshold-review.key.json")
    for path, rows in ((blind_path, items), (key_path, key)):
        path.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "eligible_cases": counts,
        "sampled_cases": {group: sum(c.group == group for c in sample) for group in counts},
        "blind_file": blind_path.name,
        "key_file": key_path.name,
    }
