"""Writes the readable report."""

from collections import Counter
from collections.abc import Iterable
from statistics import median
from typing import Any

from evals.judge import CRITERIA, MODEL, SCALE

SYMBOLS = {"good": "✅", "weak": "🟡", "fail": "❌", "error": "⚠️"}


def seconds(values: Iterable[float | None]) -> str:
    known = [value for value in values if value is not None]
    return f"{median(known):.1f} s" if known else "-"


def one_line(text: str) -> str:
    return " ".join(text.split())


def cell(text: str) -> str:
    return one_line(text).replace("|", "\\|")


def write_report(
    run: dict[str, Any],
    results: list[dict[str, Any]],
    before: list[dict[str, Any]] | None = None,
) -> str:
    parts = [
        heading(run, results),
        overview(results),
        table(results),
        unstable(results),
    ]
    if before:
        parts.insert(1, comparison(before, results))
    parts += [details(results), explanation()]
    return "\n\n".join(part for part in parts if part) + "\n"


def heading(run: dict[str, Any], results: list[dict[str, Any]]) -> str:
    answers = [answer for result in results for answer in result["answers"]]
    lines = [
        f"# How good the answers are: {run['label']}",
        "",
        (
            f"{len(results)} questions, {len(answers)} answers, asked on "
            f"{run['facts']['today']} at {run['url']}, up to {run['parallel']} at once."
        ),
    ]
    if run["stopped"]:
        lines += ["", f"**This run is not complete: {run['stopped']}**"]
    unjudged = sum(not answer["judge"] and not answer["error"] for answer in answers)
    if unjudged:
        lines += ["", f"**{unjudged} answers were checked by rules only, not judged.**"]
    return "\n".join(lines)


def overview(results: list[dict[str, Any]]) -> str:
    def row(name: str, group: list[dict[str, Any]]) -> str:
        verdicts = Counter(v for result in group for v in result["verdicts"])
        answers = [a for r in group for a in r["answers"] if not a["error"]]
        counts = " | ".join(str(verdicts[verdict]) for verdict in SYMBOLS)
        first = seconds(a["first_step_seconds"] for a in answers)
        total = seconds(a["total_seconds"] for a in answers)
        slow = sum(result["slow"] for result in group)
        return f"| {name} | {len(group)} | {counts} | {first} | {total} | {slow} |"

    lines = [
        "## Summary",
        "",
        "| Kind | Questions | Good | Weak | Fail | Error | First step | Whole answer | Too slow |",
        "| --- | --: | --: | --: | --: | --: | --: | --: | --: |",
        row("**All**", results),
    ]
    with_github = [r for r in results if "github" in r["question"].get("sources", [])]
    if with_github:
        lines.append(row("**Should read GitHub**", with_github))
    for category in dict.fromkeys(r["question"]["category"] for r in results):
        group = [r for r in results if r["question"]["category"] == category]
        lines.append(row(category, group))
    lines += [
        "",
        "Good, weak, fail and error count answers. Times are the middle value.",
    ]
    return "\n".join(lines)


def table(results: list[dict[str, Any]]) -> str:
    lines = [
        "## Every question",
        "",
        "| Question | Rounds | Middle time | Longest | Limit | Route | Sources used |",
        "| --- | --- | --: | --: | --: | --- | --- |",
    ]
    for result in results:
        question, answers = result["question"], result["answers"]
        rounds = " ".join(SYMBOLS[verdict] for verdict in result["verdicts"])
        routes = ", ".join(sorted({a["route"] or "-" for a in answers}))
        sources = ", ".join(sorted({s for a in answers for s in a["sources"]})) or "-"
        middle = seconds(result["seconds"]) + (" 🐢" if result["slow"] else "")
        longest = f"{max(result['seconds']):.1f} s" if result["seconds"] else "-"
        lines.append(
            f"| `{question['id']}` {cell(question['message'])} | {rounds} | {middle} "
            f"| {longest} | {question['max_seconds']} s | {routes} | {sources} |"
        )
    return "\n".join(lines)


def reasons_by_round(result: dict[str, Any]) -> dict[str, list[int]]:
    rounds: dict[str, list[int]] = {}
    for answer, score in zip(result["answers"], result["scores"], strict=True):
        for reason in score["reasons"]:
            rounds.setdefault(reason, []).append(answer["round"])
    return rounds


def unstable(results: list[dict[str, Any]]) -> str:
    changing = [result for result in results if not result["stable"]]
    if all(len(result["answers"]) < 2 for result in results):
        return "## Unstable questions\n\nAsked once, so this run cannot tell."
    if not changing:
        return "## Unstable questions\n\nNone: every round had the same verdict."
    lines = ["## Unstable questions", "", "The verdict changed between rounds.", ""]
    for result in changing:
        verdicts = ", ".join(result["verdicts"])
        lines.append(f"- `{result['question']['id']}`: {verdicts}")
        for reason, rounds in reasons_by_round(result).items():
            lines.append(f"  - {reason}: round {', '.join(map(str, rounds))}")
    return "\n".join(lines)


def comparison(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> str:
    earlier = {result["question"]["id"]: result for result in before}
    lines = [
        "## Compared with the earlier run",
        "",
        "| Question | Before | After | Time before | Time after | New problems |",
        "| --- | --- | --- | --: | --: | --- |",
    ]
    for result in after:
        name = result["question"]["id"]
        if name not in earlier:
            continue
        old = earlier[name]
        new = [r for r in reasons_by_round(result) if r not in reasons_by_round(old)]
        lines.append(
            f"| `{name}` | {' '.join(SYMBOLS[v] for v in old['verdicts'])} "
            f"| {' '.join(SYMBOLS[v] for v in result['verdicts'])} "
            f"| {seconds(old['seconds'])} | {seconds(result['seconds'])} "
            f"| {cell('; '.join(new)) or '-'} |"
        )
    lines += ["", "Both runs were scored with today's rules, but judged when asked."]
    return "\n".join(lines)


def details(results: list[dict[str, Any]]) -> str:
    parts = ["## Answers"]
    for result in results:
        question = result["question"]
        parts.append(f"### `{question['id']}` {question['message']}")
        parts += [
            f"> _{t['role']}:_ {t['content']}" for t in question.get("history", [])
        ]
        for answer, score in zip(result["answers"], result["scores"], strict=True):
            parts.append(describe_answer(answer, score))
    return "\n\n".join(parts)


def describe_answer(answer: dict[str, Any], score: dict[str, Any]) -> str:
    slow = ", too slow" if score["slow"] else ""
    lines = [
        "<details>",
        (
            f"<summary>{SYMBOLS[score['verdict']]} Round {answer['round']}: "
            f"{score['verdict']}, {answer['total_seconds']:.1f} s{slow}</summary>"
        ),
        "",
        *(f"> {line}".rstrip() for line in answer["reply"].splitlines()),
        "",
    ]
    for reason, detail in score["reasons"].items():
        lines.append(f"- **{reason}** {one_line(detail)}".rstrip())
    if judgement := answer["judge"]:
        for name in CRITERIA:
            if judgement[name] == 2:
                lines.append(f"- {name} 2/2: {one_line(judgement[f'{name}_reason'])}")
        if judgement["unchecked_claims"]:
            claims = one_line("; ".join(judgement["unchecked_claims"]))
            lines.append(f"- Not checked against a public source: {claims}")
    return "\n".join([*lines, "", "</details>"])


def explanation() -> str:
    return f"""\
## How to read this

- ✅ good: every rule passed and the judge gave 2 everywhere.
- 🟡 weak: the facts are right, but the form is not (length, sources) or the judge gave a 1.
- ❌ fail: a fact is wrong or missing, or the judge gave a 0.
- ⚠️ error: the site did not answer.
- 🐢 the middle time is over the limit. Speed does not change the verdict.

Rules check facts, `{MODEL}` judges the rest with this scale:

```text
{SCALE}
```"""
