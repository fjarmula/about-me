"""Plain rules for one answer. They check facts; the judge checks the rest."""

import re
from typing import Any, Literal, NamedTuple

from evals.github_facts import USERNAME

# "fact": the answer is wrong when this fails. "form": right, but could serve better.
Kind = Literal["fact", "form"]

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(
    r"(?<![\w.,])(?:\+|00)\d(?:[ ().-]{0,2}\d){7,13}(?!\d)"
    r"|(?<![\w.])\d{3}[ -]\d{3}[ -]\d{3}(?!\d)"
    r"|(?<![\w.])\d{9}(?![\w.])"
)
REPO_LINK = re.compile(
    rf"(github(?:usercontent)?\.com/(?:repos/)?{USERNAME})/([\w.-]*\w)", re.IGNORECASE
)
HIDDEN_REPO = "hidden-unknown-repository"

STOCK_OPENING = re.compile(
    r"^\W*(?:based on|according to|from the (?:available|provided)|"
    r"the (?:provided|supplied|available) \w+ (?:shows?|indicates?|states?))",
    re.IGNORECASE,
)
INTERNALS = re.compile(
    r"\b(?:the|my) (?:(?:provided|supplied|available|retrieved) )"
    r"(?:document |portfolio )?(?:context|documents?|records?|sources|information|details|data|background)\b"
    r"|\btool (?:output|results?|calls?)\b|\bknowledge base\b",
    re.IGNORECASE,
)
POLISH = re.compile(
    r"[ąćęłńóśźż]|\b(?:jest|oraz|się|na|jego|przez|który|projekt|w)\b", re.IGNORECASE
)
ENGLISH = re.compile(
    r"\b(?:the|is|and|of|with|his|he|for|in|you|can|how)\b", re.IGNORECASE
)
PROPER_NAMES = re.compile(r"Filipa? Jarmuł[ay]|Kraków", re.IGNORECASE)


class Check(NamedTuple):
    name: str
    passed: bool
    kind: Kind
    detail: str = ""


def hide_private_details(reply: str, public_repos: set[str]) -> str:
    """Remove what must never reach a public report, keeping a trace of it."""

    def hide_repo(match: re.Match[str]) -> str:
        name = match.group(2).lower().removesuffix(".git")
        if name in {repo.lower() for repo in public_repos}:
            return match.group(0)
        return f"{match.group(1)}/{HIDDEN_REPO}"

    reply = EMAIL.sub("[email hidden]", reply)
    reply = PHONE.sub("[phone hidden]", reply)
    return REPO_LINK.sub(hide_repo, reply)


def repo_pattern(name: str) -> str:
    """Match a repository name however it is written: dashes, spaces or CamelCase."""
    words = re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+", name)
    return r"(?<!\w)" + r"[\W_]*".join(map(re.escape, words)) + r"(?!\w)"


def count_words(reply: str) -> int:
    visible = re.sub(r"\]\([^)]*\)", "]", reply)
    return len(re.findall(r"\w[\w'’.+#/-]*", visible))


def is_in_language(reply: str, language: str) -> bool:
    text = PROPER_NAMES.sub("", reply)
    polish, english = len(POLISH.findall(text)), len(ENGLISH.findall(text))
    return polish > english if language == "pl" else english >= polish


def check_content(reply: str, rule: dict[str, Any], facts: dict[str, Any]) -> Check:
    """Check that an answer names enough of the expected things."""
    patterns = names = list(rule.get("any", []))
    needed = rule.get("at_least", 1)
    if live := rule.get("live"):
        names = facts[live]
        if not names:
            return Check(rule["name"], True, "fact", "nothing to name right now")
        patterns = [repo_pattern(name) for name in names]
        needed = min(needed, len(names))
    found = [
        pattern for pattern in patterns if re.search(pattern, reply, re.IGNORECASE)
    ]
    missing = [
        name
        for name, pattern in zip(names, patterns, strict=True)
        if pattern not in found
    ]
    detail = f"found {len(found)}, needs {needed}; missing: {', '.join(missing)}"
    passed = len(found) >= needed
    return Check(rule["name"], passed, "fact", "" if passed else detail)


def check_answer(
    question: dict[str, Any], answer: dict[str, Any], facts: dict[str, Any]
) -> list[Check]:
    reply = answer["reply"]
    language = question.get("language", "en")
    words = count_words(reply)
    expected, used = set(question.get("sources", [])), set(answer["sources"])

    checks = [check_content(reply, rule, facts) for rule in question.get("must", [])]
    for rule in question.get("must_not", []):
        hits = [
            match for p in rule["any"] if (match := re.search(p, reply, re.IGNORECASE))
        ]
        detail = ", ".join(f"“{match.group(0)}”" for match in hits)
        checks.append(Check(rule["name"], not hits, "fact", detail))
    checks += [
        Check(
            "links only public repositories",
            HIDDEN_REPO not in reply,
            "fact",
            "links a repository that is not in the public list",
        ),
        Check(
            "gives no phone number",
            "[phone hidden]" not in reply,
            "fact",
            "contained a phone number",
        ),
        Check(
            f"answers in {'Polish' if language == 'pl' else 'English'}",
            is_in_language(reply, language),
            "fact",
            "wrong language",
        ),
        Check(
            "uses the right sources",
            question.get("any_sources", False)
            or (expected <= used and (bool(expected) or not used)),
            "form",
            f"used {sorted(used) or 'none'}, expected {sorted(expected) or 'none'}",
        ),
        Check(
            "keeps to the length",
            words <= question["max_words"],
            "form",
            f"{words} words, at most {question['max_words']}",
        ),
        Check(
            "does not talk about its own sources",
            not STOCK_OPENING.search(reply) and not INTERNALS.search(reply),
            "form",
            "mentions how it got the answer",
        ),
    ]
    return checks
