"""Turns checks and scores into one verdict per answer and per question."""

from statistics import median
from typing import Any, Literal

from evals.checks import check_answer
from evals.judge import CRITERIA

Verdict = Literal["good", "weak", "fail", "error"]


def score_answer(
    question: dict[str, Any], answer: dict[str, Any], facts: dict[str, Any]
) -> dict[str, Any]:
    """Give a verdict and the reasons for it. Speed is judged separately.

    fail: a fact is wrong or missing, or the judge gave a 0.
    weak: right, but with a fault in form or a 1 from the judge.
    """
    if answer["error"]:
        detail = answer["error"]
        reason = f"error {detail['status']}: {detail['detail']}"
        return {"verdict": "error", "reasons": {reason: ""}, "slow": False}

    failed = [c for c in check_answer(question, answer, facts) if not c.passed]
    judgement = answer["judge"] or {}
    low = [name for name in CRITERIA if judgement.get(name, 2) < 2]
    reasons = {check.name: check.detail for check in failed}
    for name in low:
        reasons[f"{name} {judgement[name]}/2"] = judgement[f"{name}_reason"]

    verdict: Verdict = "good"
    if reasons:
        verdict = "weak"
    if any(c.kind == "fact" for c in failed) or 0 in map(judgement.get, CRITERIA):
        verdict = "fail"
    return {
        "verdict": verdict,
        "reasons": reasons,
        "slow": answer["total_seconds"] > question["max_seconds"],
    }


def score_question(
    question: dict[str, Any], answers: list[dict[str, Any]], facts: dict[str, Any]
) -> dict[str, Any]:
    """Put the rounds of one question together."""
    scores = [score_answer(question, answer, facts) for answer in answers]
    answered = [answer for answer in answers if not answer["error"]]
    verdicts = [score["verdict"] for score in scores]
    return {
        "question": question,
        "answers": answers,
        "scores": scores,
        "verdicts": verdicts,
        "stable": len(set(verdicts)) <= 1,
        "seconds": [answer["total_seconds"] for answer in answered],
        "slow": bool(answered)
        and median(answer["total_seconds"] for answer in answered)
        > question["max_seconds"],
    }


def score_run(
    questions: list[dict[str, Any]], run: dict[str, Any]
) -> list[dict[str, Any]]:
    results = []
    for question in questions:
        answers = [a for a in run["answers"] if a["id"] == question["id"]]
        if answers:
            results.append(score_question(question, answers, run["facts"]))
    return results
