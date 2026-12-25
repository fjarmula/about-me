"""Ask a running site the questions in questions.toml and report on the answers.

Run by hand only: every question costs quota that is shared with the live site.
"""

import argparse
import json
import logging
import os
import sys
import threading
import tomllib
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from evals.checks import hide_private_details
from evals.client import ask
from evals.github_facts import describe, load_facts
from evals.judge import judge
from evals.report import write_report
from evals.scoring import score_run

QUESTIONS = Path(__file__).with_name("questions.toml")
MAX_PARALLEL = 3
QUOTA_STATUS = 429
logger = logging.getLogger(__name__)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m evals", description=__doc__)
    parser.add_argument(
        "--url", default="http://127.0.0.1:5001", help="the site to ask"
    )
    parser.add_argument(
        "--only", nargs="+", metavar="ID", help="ask only these questions"
    )
    parser.add_argument("--rounds", type=int, default=3, help="times to ask each (3)")
    parser.add_argument(
        "--parallel",
        type=int,
        default=MAX_PARALLEL,
        choices=range(1, MAX_PARALLEL + 1),
        help="questions asked at once",
    )
    parser.add_argument("--no-judge", action="store_true", help="use the rules only")
    parser.add_argument("--label", default="unnamed run", help="what is measured")
    parser.add_argument("--save", metavar="NAME", help="write NAME.md and NAME.json")
    parser.add_argument(
        "--compare", type=Path, metavar="JSON", help="an earlier run to compare with"
    )
    parser.add_argument(
        "--from",
        dest="saved",
        type=Path,
        metavar="JSON",
        help="report on saved answers again instead of asking",
    )
    parser.add_argument(
        "--rejudge", action="store_true", help="with --from: judge the answers again"
    )
    return parser.parse_args()


def load_questions(only: list[str] | None) -> list[dict[str, Any]]:
    questions = tomllib.loads(QUESTIONS.read_text(encoding="utf-8"))["questions"]
    if not only:
        return questions
    if unknown := set(only) - {question["id"] for question in questions}:
        sys.exit(f"Unknown questions: {', '.join(sorted(unknown))}")
    return [question for question in questions if question["id"] in only]


def judge_answer(
    question: dict[str, Any],
    answer: dict[str, Any],
    facts: dict[str, Any],
    quota_used_up: threading.Event,
) -> None:
    if answer["error"]:
        return
    reference = f"{question['facts']}\n\n" + describe(
        facts, question.get("readmes", [])
    )
    try:
        answer["judge"] = judge(question, answer["reply"], reference)
    except Exception as error:
        logger.warning("Could not judge %s", question["id"], exc_info=True)
        if "RESOURCE_EXHAUSTED" in str(error):
            quota_used_up.set()


def rejudge(
    run: dict[str, Any], questions: list[dict[str, Any]], parallel: int
) -> None:
    by_id = {question["id"]: question for question in questions}
    quota_used_up = threading.Event()

    def judge_again(answer: dict[str, Any]) -> None:
        if answer["id"] in by_id and not quota_used_up.is_set():
            answer["judge"] = None
            judge_answer(by_id[answer["id"]], answer, run["facts"], quota_used_up)

    with ThreadPoolExecutor(parallel) as judges:
        list(judges.map(judge_again, run["answers"]))
    if quota_used_up.is_set():
        sys.exit("The quota ran out. Nothing was saved, so the old scores are kept.")


def run_questions(
    arguments: argparse.Namespace, questions: list[dict[str, Any]]
) -> dict[str, Any]:
    facts = load_facts({r for q in questions for r in q.get("readmes", [])})
    public_repos = {repo["name"] for repo in facts["repositories"]}
    quota_used_up = threading.Event()

    def ask_one(question: dict[str, Any], number: int) -> dict[str, Any] | None:
        if quota_used_up.is_set():
            return None
        answer = ask(arguments.url, question["message"], question.get("history", []))
        answer["reply"] = hide_private_details(answer["reply"], public_repos)
        error = answer["error"]
        if error and error["status"] == QUOTA_STATUS:
            quota_used_up.set()
        outcome = f"error {error['status']}" if error else "answered"
        print(
            f"round {number} {question['id']}: {outcome}, {answer['total_seconds']} s",
            file=sys.stderr,
        )
        return {"id": question["id"], "round": number, **answer, "judge": None}

    def judge_one(question: dict[str, Any], asked: Future[Any]) -> None:
        answer = asked.result()
        if answer and not quota_used_up.is_set():
            judge_answer(question, answer, facts, quota_used_up)

    # The first request after a start loads the AI libraries. Do not measure that.
    if error := ask(arguments.url, "Hello", [])["error"]:
        sys.exit(f"The site at {arguments.url} does not answer: {error['detail']}")

    # Judging has its own workers, so that it never holds up a question. Whole rounds
    # come first: when the quota runs out, every question has been asked equally often.
    asked: list[Future[Any]] = []
    with (
        ThreadPoolExecutor(arguments.parallel) as askers,
        ThreadPoolExecutor(arguments.parallel) as judges,
    ):
        judged = []
        for number in range(1, arguments.rounds + 1):
            for question in questions:
                asked.append(askers.submit(ask_one, question, number))
                if not arguments.no_judge:
                    judged.append(judges.submit(judge_one, question, asked[-1]))
        for future in judged:
            future.result()

    return {
        "label": arguments.label,
        "url": arguments.url,
        "parallel": arguments.parallel,
        "stopped": "the quota ran out." if quota_used_up.is_set() else None,
        "facts": facts,
        "answers": [answer for future in asked if (answer := future.result())],
    }


def main() -> None:
    arguments = parse_arguments()
    questions = load_questions(arguments.only)
    asks_judge = arguments.rejudge if arguments.saved else not arguments.no_judge
    if asks_judge and not os.getenv("GEMINI_API_KEY"):
        sys.exit("Set GEMINI_API_KEY for the judge, or use --no-judge.")
    if arguments.saved:
        run = json.loads(arguments.saved.read_text(encoding="utf-8"))
        if arguments.rejudge:
            rejudge(run, questions, arguments.parallel)
    else:
        run = run_questions(arguments, questions)

    if arguments.save:
        # First of all, so that no later error can lose answers that cost quota.
        data = json.dumps(run, ensure_ascii=False, indent=2) + "\n"
        Path(f"{arguments.save}.json").write_text(data, encoding="utf-8")

    before = None
    if arguments.compare:
        earlier = json.loads(arguments.compare.read_text(encoding="utf-8"))
        before = score_run(questions, earlier)
    report = write_report(run, score_run(questions, run), before)
    if arguments.save:
        Path(f"{arguments.save}.md").write_text(report, encoding="utf-8")
    print(report)
    if run["stopped"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
