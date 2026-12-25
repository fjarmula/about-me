import re
import threading
import time
import unittest
from html.parser import HTMLParser
from unittest.mock import patch

from app import markdown_renderer
from app.markdown_renderer import normalize_markdown, render_markdown


class _Elements(HTMLParser):
    """Collect what a browser would create from the HTML."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.tags: set[str] = set()
        self.attributes: set[str] = set()
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs) -> None:
        self.tags.add(tag)
        self.attributes.update(name for name, _ in attrs)


class FormulaTests(unittest.TestCase):
    def assertFormula(self, text: str) -> None:
        self.assertIn("<math", render_markdown(text), text)

    def assertNoFormula(self, text: str) -> None:
        self.assertNotIn("<math", render_markdown(text), text)

    def test_reported_example(self) -> None:
        self.assertEqual(
            render_markdown(r"Look at $H \rightarrow \tau\tau$."),
            '<p>Look at <math><mi>H</mi><mo stretchy="false">→</mo>'
            "<mi>τ</mi><mi>τ</mi></math>.</p>\n",
        )

    def test_all_delimiters(self) -> None:
        for text, display in (
            ("a $x$ b", False),
            (r"a \(x\) b", False),
            ("a $$x$$ b", True),
            (r"a \[x\] b", True),
            ("$$\nx\n$$", True),
            ("\\[\nx\n\\]", True),
        ):
            with self.subTest(text):
                html = render_markdown(text)
                tag = '<math display="block">' if display else "<math>"
                self.assertIn(f"{tag}<mi>x</mi></math>", html)
                self.assertNotRegex(html, r"[$\\]")

    def test_formula_next_to_text(self) -> None:
        for text in ("**$x$**", "_$x$_", "the $n$th", "$k$-means", "($x$)", "$pp$"):
            self.assertFormula(text)

    def test_prices_stay_text(self) -> None:
        for text in (
            "$5 to $10",
            "from $5-$10",
            "$5 and 10 US$ today",
            "US$5 or US$6",
            "$5",
            "$100M (up from $80M)",
            "$HOME/$USER",
            "$$ signs and $$ more",
        ):
            with self.subTest(text):
                self.assertEqual(render_markdown(text), f"<p>{text}</p>\n")

    def test_price_before_formula(self) -> None:
        html = render_markdown(r"It costs $5 ($\tau$) and $x$")
        self.assertIn("costs $5 (<math>", html)
        self.assertEqual(html.count("<math"), 2)

    def test_escaped_delimiters_stay_text(self) -> None:
        self.assertEqual(render_markdown(r"\$x\$"), "<p>$x$</p>\n")
        self.assertEqual(render_markdown(r"\(see below\)"), "<p>(see below)</p>\n")
        self.assertNoFormula(r"\\(x\\)")
        self.assertEqual(
            render_markdown(r"see \[1, 2\] and \[sic\]"),
            "<p>see [1, 2] and [sic]</p>\n",
        )

    def test_link_with_price_stays_a_link(self) -> None:
        self.assertEqual(
            render_markdown("[$5](https://a_b.c/?x=1) or 10$"),
            '<p><a href="https://a_b.c/?x=1">$5</a> or 10$</p>\n',
        )

    def test_code_stays_as_it_is(self) -> None:
        for text in (
            r"`$x$ \(x\)`",
            "```\n$x$\n\\[\nx\n\\]\n$$\nx\n$$\n```",
            "    $$x$$",
            "costs $5 for `a$b`",
        ):
            with self.subTest(text):
                self.assertNoFormula(text)
        self.assertIn("<code>$x$</code>", render_markdown("`$x$`"))

    def test_block_formula_is_not_read_as_markdown(self) -> None:
        html = render_markdown("So:\n$$\na\n- b\n= c\n\n+ d\n$$\nEnd")
        self.assertTrue(html.startswith("<p>So:</p>\n<p><math"))
        self.assertTrue(html.endswith("</math></p>\n<p>End</p>\n"))
        self.assertNotIn("<li>", html)

    def test_block_formula_inside_containers(self) -> None:
        self.assertRegex(
            render_markdown("- a\n  $$\n  x\n  $$\n- b"), "(?s)<li>.*<math"
        )
        self.assertIn("<blockquote>\n<p><math", render_markdown("> $$\n> x\n> $$"))

    def test_line_break_with_spacing_does_not_close_formula(self) -> None:
        text = "\\[\n\\begin{matrix} a \\\\[2pt] b \\end{matrix}\n\\]"
        self.assertEqual(render_markdown(text).count("<mtr>"), 2)

    def test_common_formulas_are_supported(self) -> None:
        for latex in (
            r"\frac{1}{2} \sum_{i=1}^{n} x_i^2",
            r"\begin{pmatrix} a & b \\ c & d \end{pmatrix}",
            r"\begin{aligned} a &= b \\ &= c \end{aligned}",
            r"f(x) = \begin{cases} 1 & x > 0 \\ 0 & x \le 0 \end{cases}",
            r"\underset{x}{\arg\max}\; f(x)",
            r"a \equiv b \pmod n",
            r"\text{softmax}\left(\frac{QK^\top}{\sqrt{d_k}}\right)V",
            r"\mathcal{L} = \bar\psi (i\gamma^\mu D_\mu - m)\psi",
            r"\textrm{GeV} \textbf{b} \textit{i} \texttt{c} \emph{e}",
        ):
            with self.subTest(latex):
                self.assertFormula(f"${latex}$")
                self.assertFormula(f"$$\n{latex}\n$$")

    def test_unreadable_formula_is_shown_as_text(self) -> None:
        for text in (r"$\unknown{*a*}$", r"$\frac{1}$", "$x^$", r"\[ {a \]", "$a}$"):
            with self.subTest(text):
                self.assertEqual(render_markdown(text), f"<p>{text}</p>\n")

    def test_converter_failure_is_shown_as_text(self) -> None:
        with patch.object(markdown_renderer, "_converter") as converter:
            converter.convert_with_local_state.side_effect = RuntimeError("broken")
            self.assertEqual(render_markdown("$a<b$"), "<p>$a&lt;b$</p>\n")

    def test_unexpected_converter_output_is_not_used(self) -> None:
        for output in (
            "<math><a href='#x'>x</a></math>",
            "<math><mi onclick='x'>x</mi></math>",
            "<math><mi style='background:url(//example.com)'>x</mi></math>",
            "<math><mi class='bubble'>x</mi></math>",
            "<math><mspace width='99999em'/></math>",
            "<math><script>x</script></math>",
            "<math><mi>x</math>",
            "<mi>x</mi>",
        ):
            with (
                self.subTest(output),
                patch.object(markdown_renderer, "_converter") as converter,
            ):
                converter.convert_with_local_state.return_value = output
                self.assertEqual(render_markdown("$x$"), "<p>$x$</p>\n")

    def test_formula_cannot_add_html(self) -> None:
        hostile = (
            "<img src=x onerror=alert(1)>",
            r"\text{<img src=x onerror=alert(1)>}",
            r"\text{</math><script>alert(1)</script>}",
            r"\text{<b onclick=alert(1)}",
            r"\text{<!--}",
            r"\text{&lt;img src=x&gt;}",
            r"\operatorname{<img src=x>}",
            r"\unknown{<img src=x>}",
            r"\href{javascript:alert(1)}{x}",
            r"\text{\href{javascript:alert(1)}{x}}",
            r"\url{javascript:alert(1)}",
            r"\color{red\" onclick=\"alert(1)}{x}",
            r'\color{red" onclick="alert(1)}{x}',
            r'\hspace{1em" onclick="alert(1)}',
            r"\class{bubble}{x}",
            r"\style{background:url(//example.com)}{x}",
            r"\label{a}\eqref{a}",
            r'\label{a" onclick="alert(1)}\eqref{a" onclick="alert(1)}',
            r"\tag{<img src=x>} x",
            r"\begin{array}{c<img>} x \end{array}",
            r"\begin{<img src=x>} x \end{<img src=x>}",
        )
        allowed_tags = markdown_renderer._ALLOWED_TAGS | {"p"}
        allowed_attributes = markdown_renderer._ALLOWED_ATTRIBUTES | {"class"}
        for latex in hostile:
            for text in (
                f"${latex}$",
                f"$${latex}$$",
                rf"\({latex}\)",
                f"\\[\n{latex}\n\\]",
                f"${latex}",
            ):
                with self.subTest(text):
                    found = _Elements(render_markdown(text))
                    self.assertLessEqual(found.tags, allowed_tags)
                    self.assertLessEqual(found.attributes, allowed_attributes)

    def test_raw_html_outside_formulas_stays_blocked(self) -> None:
        html = render_markdown("<img src=x> $x$ <script>alert(1)</script>")
        self.assertEqual(_Elements(html).tags, {"p", "math", "mi"})


class FormulaLimitTests(unittest.TestCase):
    def test_nesting_does_not_crash_the_server(self) -> None:
        """An overflow would kill this test run, so a small stack is the hard case."""
        cap = markdown_renderer._MAX_FORMULA_LENGTH
        nested = [
            unit * (cap // len(unit)) + end
            for unit, end in (
                ("{", ""),
                (r"\sqrt", " x"),
                (r"\hat", " x"),
                (r"\not", " x"),
                (r"\bf", " x"),
                (r"\color{red}", "x"),
                ("x^{", ""),
                ("{%}\n", ""),
                (r"\sqrt[", ""),
                (r"\left(", ""),
                (r"\begin{matrix}", ""),
            )
        ]
        nested += [
            "{" * 5000 + "x" + "}" * 5000,
            "{" * 400 + "x" + "}" * 400,
            "{" * 50 + "x" + "}" * 50,
            r"\pmod{" * 45 + "x" + "}" * 45,
            r"\def\a#1{" + r"\sqrt" * 90 + "{#1}}" + r"\a{" * 45 + "x" + "}" * 45,
            r"\newcommand{\a}{" + r"\sqrt" * 90 + "}" + r"\a" * 200 + " x",
        ]
        results = []

        def render_all() -> None:
            results.extend(render_markdown(f"$${latex}$$") for latex in nested)

        previous = threading.stack_size(1024 * 1024)
        try:
            thread = threading.Thread(target=render_all)
            thread.start()
        finally:
            threading.stack_size(previous)
        thread.join()
        self.assertEqual(len(results), len(nested))

    def test_macros_are_not_expanded(self) -> None:
        for latex in (r"\def\a{x}\a", r"\let\a=x \a", r"\newcommand{\a}{x}\a"):
            self.assertNotIn("<math", render_markdown(f"$${latex}$$"))

    def test_too_long_formula_is_shown_as_text(self) -> None:
        text = "$" + "x+" * 600 + "x$"
        self.assertEqual(render_markdown(text), f"<p>{text}</p>\n")

    def test_long_hostile_answers_finish_quickly(self) -> None:
        for text in (
            "$a " * 10000,
            "$$ a\n" * 5000,
            "\\[\n" * 10000,
            r"\(" * 10000,
            "$" + "\\" * 30000 + "$",
            "$" + r"\$" * 15000,
            "$x^2$ " * 5000,
            "".join("`" * count + " " for count in range(1, 250)),
        ):
            with self.subTest(text[:10]):
                started = time.perf_counter()
                render_markdown(text)
                self.assertLess(time.perf_counter() - started, 5)


class NormalizeMarkdownTests(unittest.TestCase):
    def test_list_markers_in_paragraphs_are_repaired(self) -> None:
        self.assertEqual(
            normalize_markdown("Skills: * **A** * **B** 1. **C**"),
            "Skills:\n\n- **A**\n\n- **B**\n\n1. **C**",
        )

    def test_list_markers_next_to_prices_and_formulas_are_repaired(self) -> None:
        self.assertEqual(
            normalize_markdown("From $5: * **$x$** * **B** for $10"),
            "From $5:\n\n- **$x$**\n\n- **B** for $10",
        )

    def test_formulas_and_code_are_not_changed(self) -> None:
        for body in ("a * **b**", "y = 2. **c**", "2 * 3 * x", "x = 1. 2"):
            for template in ("${}$", r"\({}\)", "$${}$$", "\\[\n{}\n\\]", "`{}`"):
                text = f"So {template.format(body)} end"
                with self.subTest(text):
                    self.assertEqual(normalize_markdown(text), text)

    def test_asterisks_in_formula_are_kept(self) -> None:
        html = render_markdown("$a*b*c$ and $f^* g^*$")
        self.assertEqual(len(re.findall("∗|\\*", html)), 4)
        self.assertNotIn("<em>", html)


if __name__ == "__main__":
    unittest.main()
