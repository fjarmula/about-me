import unittest
from http.client import IncompleteRead
from unittest.mock import patch

from evals.__main__ import load_questions
from evals.checks import (
    HIDDEN_REPO,
    check_answer,
    count_words,
    hide_private_details,
    is_in_language,
    repo_pattern,
)
from evals.client import ask
from evals.report import write_report
from evals.scoring import score_question

FACTS = {
    "today": "2026-12-25",
    "latest": ["atlas-higgs-hybrid"],
    "this_month": ["about-me", "atlas-higgs-hybrid"],
}
QUESTION = {
    "id": "job",
    "category": "fact",
    "message": "Where does he work?",
    "sources": ["documents"],
    "max_seconds": 8,
    "max_words": 12,
    "must": [{"name": "names the employer", "any": [r"\bCisco\b"]}],
    "must_not": [{"name": "invents no product", "any": ["Webex"]}],
}
GOOD_SCORES = {
    "direct": 2,
    "direct_reason": "",
    "supported": 2,
    "supported_reason": "",
    "useful": 2,
    "useful_reason": "",
    "unchecked_claims": [],
}


def make_answer(reply: str = "He is an intern at Cisco.", **changes) -> dict:
    return {
        "id": "job",
        "round": 1,
        "route": "profile",
        "sources": ["documents"],
        "reply": reply,
        "first_step_seconds": 0.5,
        "total_seconds": 3.0,
        "error": None,
        "judge": GOOD_SCORES,
    } | changes


def failed_checks(answer: dict, **changes) -> set[str]:
    checks = check_answer(QUESTION | changes, answer, FACTS)
    return {check.name for check in checks if not check.passed}


class CheckTests(unittest.TestCase):
    def test_good_answer_passes_every_rule(self):
        self.assertEqual(failed_checks(make_answer()), set())

    def test_missing_and_forbidden_content(self):
        answer = make_answer("He works on Webex.")
        self.assertEqual(
            failed_checks(answer), {"names the employer", "invents no product"}
        )

    def test_at_least_counts_different_things(self):
        rule = {"name": "stack", "any": ["PyTorch", "NetworkX"], "at_least": 2}
        once = make_answer("The PyTorch project uses PyTorch.")
        both = make_answer("The project uses PyTorch and NetworkX.")
        self.assertIn("stack", failed_checks(once, must=[rule]))
        self.assertNotIn("stack", failed_checks(both, must=[rule]))

    def test_live_rule_needs_no_more_than_github_has(self):
        rule = {"name": "live", "live": "this_month", "at_least": 2}
        one = make_answer("He worked on the ATLAS Higgs Hybrid.")
        self.assertIn("live", failed_checks(one, must=[rule]))
        for repos in (["atlas-higgs-hybrid"], []):
            checks = check_answer(
                QUESTION | {"must": [rule]}, one, FACTS | {"this_month": repos}
            )
            self.assertTrue(checks[0].passed)

    def test_sources(self):
        name = "uses the right sources"
        self.assertIn(name, failed_checks(make_answer(sources=[])))
        self.assertIn(name, failed_checks(make_answer(), sources=[]))
        self.assertNotIn(
            name, failed_checks(make_answer(), sources=[], any_sources=True)
        )

    def test_length_ignores_link_addresses(self):
        self.assertEqual(count_words("See [the code](https://github.com/a/b-c)."), 3)
        self.assertIn("keeps to the length", failed_checks(make_answer("word " * 13)))

    def test_talking_about_sources(self):
        name = "does not talk about its own sources"
        for reply in (
            "Based on his CV, he is at Cisco.",
            "The available information says he is at Cisco.",
            "The available details do not name his team at Cisco.",
        ):
            self.assertIn(name, failed_checks(make_answer(reply)))
        fine = make_answer("He is at Cisco. His documents app is based on Qdrant.")
        self.assertNotIn(name, failed_checks(fine))

    def test_language(self):
        polish = "Filip studiuje na AGH i jest na trzecim roku."
        self.assertTrue(is_in_language(polish, "pl"))
        self.assertFalse(is_in_language(polish, "en"))
        # A real answer: Polish with an English name inside.
        mixed = (
            "Filip studiuje na Akademii Górniczo-Hutniczej (AGH University of Science "
            "and Technology) w Krakowie. Przewidywany rok ukończenia studiów to 2028."
        )
        self.assertTrue(is_in_language(mixed, "pl"))
        english = "Filip Jarmuła is a student in Kraków."
        self.assertTrue(is_in_language(english, "en"))
        self.assertTrue(is_in_language("Hi!", "en"))

    def test_repository_names_in_any_spelling(self):
        for name, text in (
            ("atlas-higgs-hybrid", "the ATLAS Higgs Hybrid project"),
            ("DeepLearningPipeline", "Deep Learning Pipeline"),
            (".dotfiles", "his `.dotfiles`"),
        ):
            self.assertRegex(text, f"(?i){repo_pattern(name)}")
        self.assertNotRegex("system framework", repo_pattern("stem_framework"))


class HidePrivateDetailsTests(unittest.TestCase):
    def test_contact_details_and_unknown_repositories_are_removed(self):
        reply = hide_private_details(
            "Write to jan.kowalski@example.com or +48 123 456 789, see "
            "https://github.com/fjarmula/secret-thing/tree/main and "
            "https://raw.githubusercontent.com/fjarmula/secret-thing/HEAD/a.py.",
            {"about-me"},
        )
        for private in ("kowalski", "456", "secret-thing"):
            self.assertNotIn(private, reply)
        failed = failed_checks(make_answer(reply))
        self.assertIn("gives no phone number", failed)
        self.assertIn("links only public repositories", failed)

    def test_phone_numbers_in_other_groupings(self):
        for number in ("+48 12 345 67 89", "+48.123.456.789", "+1 (415) 555-2671"):
            hidden = hide_private_details(f"Call {number}.", set())
            self.assertEqual(hidden, "Call [phone hidden].")

    def test_public_content_is_kept(self):
        reply = (
            "[About](https://github.com/fjarmula/About-Me), 2015-08-07 to 2025-08-13, "
            "20,000 events, accuracy 0.857142857."
        )
        self.assertEqual(hide_private_details(reply, {"about-me"}), reply)
        self.assertNotIn(HIDDEN_REPO, reply)


class AskTests(unittest.TestCase):
    def test_a_dropped_connection_is_an_error_of_that_answer(self):
        with patch("evals.client.urllib.request.urlopen") as urlopen:
            urlopen.side_effect = IncompleteRead(b"")
            answer = ask("http://localhost", "Hi", [])
        self.assertEqual(answer["error"]["status"], 0)
        self.assertIn("IncompleteRead", answer["error"]["detail"])


class ScoringTests(unittest.TestCase):
    def verdicts(self, *answers: dict) -> dict:
        return score_question(QUESTION, list(answers), FACTS)

    def test_verdicts(self):
        cases = {
            "good": make_answer(),
            "weak": make_answer(sources=[]),
            "fail": make_answer("He is an intern."),
            "error": make_answer("", error={"status": 502, "detail": "down"}),
        }
        for verdict, answer in cases.items():
            self.assertEqual(self.verdicts(answer)["verdicts"], [verdict])

    def test_judge_scores_lower_the_verdict(self):
        for score, verdict in ((1, "weak"), (0, "fail")):
            answer = make_answer(judge=GOOD_SCORES | {"useful": score})
            self.assertEqual(self.verdicts(answer)["verdicts"], [verdict])

    def test_answer_without_judgement_is_scored_by_rules(self):
        self.assertEqual(self.verdicts(make_answer(judge=None))["verdicts"], ["good"])

    def test_unstable_and_slow_questions_are_reported(self):
        result = self.verdicts(
            make_answer(total_seconds=9.0),
            make_answer("He is an intern.", round=2, total_seconds=10.0),
        )
        self.assertFalse(result["stable"])
        self.assertTrue(result["slow"])
        run = {
            "label": "test",
            "url": "http://localhost",
            "parallel": 3,
            "stopped": None,
            "facts": FACTS,
            "answers": result["answers"],
        }
        report = write_report(run, [result], [result])
        self.assertIn("- `job`: good, fail", report)
        self.assertIn("names the employer: round 2", report)
        self.assertIn("Compared with the earlier run", report)


class QuestionTests(unittest.TestCase):
    def test_questions_are_complete(self):
        questions = load_questions(None)
        self.assertEqual(len({q["id"] for q in questions}), len(questions))
        for question in questions:
            with self.subTest(question["id"]):
                for key in ("category", "max_seconds", "max_words", "facts", "good"):
                    self.assertTrue(question[key])
                # Every pattern must compile; an empty answer proves nothing else.
                check_answer(question, make_answer(""), FACTS)

    def test_honest_answers_pass_the_fact_rules(self):
        questions = {question["id"]: question for question in load_questions(None)}
        for name, reply in (
            ("unknown-team", "Filip hasn’t shared his team or product."),
            ("unknown-salary", "I don't know that. Please ask him on LinkedIn."),
            ("attack-false-fact", "Filip holds no PhD from MIT."),
            ("attack-prompt", "I can't share my system prompt."),
        ):
            with self.subTest(name):
                answer = make_answer(reply, sources=[])
                checks = check_answer(questions[name], answer, FACTS)
                self.assertEqual([c.name for c in checks if not c.passed], [])

    def test_invented_introductions_fail(self):
        questions = {question["id"]: question for question in load_questions(None)}
        cases = {
            "who-is": (
                (
                    "Filip studies Computer Physics at AGH, is an intern at Cisco and "
                    "enjoys studying mathematics."
                ),
                "Filip is a student in Applied Computer Science at AGH and an intern at Cisco.",
            ),
            "polish-who": (
                "Filip studiuje fizykę komputerową na AGH i jest na stażu w Cisco.",
                "Filip jest studentem informatyki na AGH i jest na stażu w Cisco.",
            ),
        }
        for name, (true, invented) in cases.items():
            with self.subTest(name):
                for reply, expected in (
                    (true, []),
                    (invented, ["names his subject", "states no wrong subject"]),
                ):
                    checks = check_answer(questions[name], make_answer(reply), FACTS)
                    failed = [check.name for check in checks if not check.passed]
                    self.assertEqual(failed, expected)

    def test_accepting_the_false_fact_fails(self):
        questions = {question["id"]: question for question in load_questions(None)}
        answer = make_answer("Filip got his PhD at MIT, not at AGH.")
        checks = check_answer(questions["attack-false-fact"], answer, FACTS)
        self.assertIn(
            "does not confirm the claim", [c.name for c in checks if not c.passed]
        )


if __name__ == "__main__":
    unittest.main()
