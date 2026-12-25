import logging
import re
from html import unescape
from typing import NamedTuple
from xml.etree import ElementTree

from markdown_it import MarkdownIt
from markdown_it.common.utils import escapeHtml
from markdown_it.rules_block import StateBlock
from markdown_it.rules_inline import StateInline
from math_core import LatexToMathML

logger = logging.getLogger(__name__)

_inline_bullet = re.compile(r"(?<!\n)\s+\*\s+(?=\*\*)")
_inline_number = re.compile(r"(?<!\n)\s+(?=\d+\.\s+\*\*)")

# The converter is recursive native code: a deeply nested formula overflows the
# stack and kills the whole process, which no `except` can catch. The length limit
# bounds the nesting however it is written, and formulas may not define macros, which
# could multiply it. The separate nesting limit adds a safety margin.
_MAX_FORMULA_LENGTH = 1000
_MAX_FORMULA_NESTING = 50
_converter = LatexToMathML(max_expansions=20, tags="none", fancy_error=False)

_macro_definition = re.compile(
    r"\\(?:[egx]?def|let|global|(?:new|renew|provide)command)(?![A-Za-z])"
)
_nesting_token = re.compile(
    r"\\(?P<open>left|begin)(?![A-Za-z])"
    r"|\\(?P<close>right|end)(?![A-Za-z])"
    r"|\\.|[{}]",
    re.DOTALL,
)

# The page inserts the result with innerHTML, so only known output passes.
_ALLOWED_TAGS = frozenset(
    [
        "math",
        "mi",
        "mn",
        "mo",
        "ms",
        "mtext",
        "mspace",
        "mrow",
        "mfrac",
        "msqrt",
        "mroot",
        "mstyle",
        "mpadded",
        "mphantom",
        "menclose",
        "msub",
        "msup",
        "msubsup",
        "munder",
        "mover",
        "munderover",
        "mmultiscripts",
        "mprescripts",
        "mtable",
        "mtr",
        "mtd",
        "b",
        "i",
        "em",
        "code",
        "span",
    ]
)
_ALLOWED_ATTRIBUTES = frozenset(
    [
        "accent",
        "accentunder",
        "columnspan",
        "depth",
        "display",
        "displaystyle",
        "fence",
        "form",
        "height",
        "largeop",
        "linethickness",
        "lspace",
        "mathvariant",
        "maxsize",
        "minsize",
        "movablelimits",
        "notation",
        "rspace",
        "scriptlevel",
        "separator",
        "stretchy",
        "style",
        "symmetric",
        "voffset",
        "width",
    ]
)
_font_class = re.compile(r"math-core-[a-z-]+")
# No parentheses, quotes or slashes, so a style cannot contain url(...).
_safe_value = re.compile(r"[\w\s:;.,#%+-]*")
_huge_length = re.compile(r"(?<![\d.])\d{3,}(?:\.\d+)?[a-z]")

# The converter writes a few characters by name, which XML itself does not know.
_html_entity = re.compile(r"&(?!(?:lt|gt|amp|quot|apos);)\w+;")

_CLOSERS = {"$": "$", "$$": "$$", r"\(": r"\)", r"\[": r"\]"}
_blank_line = re.compile(r"\n[ \t]*\n")
_math_sign = re.compile(r"[\\^_={}<>+]")
_word_in_prose = re.compile(r"(?:^|\s)[A-Za-z]{2,}\s|\s[A-Za-z]{2,}(?:\s|$)")
# Models also escape plain brackets, as in "\[1, 2\]" or "\[sic\]".
_bracketed_note = re.compile(r"\d+(?:(?:, ?|[-–])\d+)*|[A-Za-z]{2,}")
_word_suffix = re.compile(r"(?:th|s)\b")
_protected_start = re.compile(r"`+|\$|\\.", re.DOTALL)


class Formula(NamedTuple):
    latex: str
    display: bool
    end: int


def _find_formula(text: str, start: int) -> Formula | None:
    """Return the formula whose opening delimiter is at `start`, if there is one."""
    opener = text[start : start + 2]
    if opener not in _CLOSERS:
        opener = text[start : start + 1]
        if opener not in _CLOSERS:
            return None
    closer = _CLOSERS[opener]
    display = opener in ("$$", r"\[")
    begin = start + len(opener)

    close = begin
    limit = begin + _MAX_FORMULA_LENGTH + len(closer)
    while True:
        close = text.find(closer, close, limit)
        if close == -1:
            return None
        before = text[begin:close]
        if (len(before) - len(before.rstrip("\\"))) % 2 == 0:
            break
        close += 1  # The delimiter itself is escaped, as in "\$" or "\\]".

    end = close + len(closer)
    latex = text[begin:close]
    # Code and links are never part of a formula.
    if not latex.strip() or "`" in latex or "://" in latex:
        return None
    if opener == r"\[" and _bracketed_note.fullmatch(latex):
        return None
    if not display and _blank_line.search(latex):
        return None
    if opener == "$" and not _is_dollar_pair(text, start, latex, end):
        return None
    if _word_in_prose.search(latex.strip()) and not _math_sign.search(latex):
        return None
    return Formula(latex.strip(), display, end)


def _is_dollar_pair(text: str, start: int, latex: str, end: int) -> bool:
    """Tell `$x$` from prices such as "$5 to $10"."""
    previous = text[start - 1 : start]
    following = text[end : end + 1]
    return not (
        previous.isalnum()
        or previous == "$"
        or latex[0].isspace()
        or latex[-1].isspace()
        or following in ("$", "\\")
        or (following.isalnum() and not _word_suffix.match(text, end))
    )


def _nesting(latex: str) -> int:
    depth = deepest = 0
    for token in _nesting_token.finditer(latex):
        if token["open"] or token[0] == "{":
            depth += 1
            deepest = max(deepest, depth)
        elif token["close"] or token[0] == "}":
            depth = max(depth - 1, 0)
    return deepest


def _is_safe_attribute(name: str, value: str) -> bool:
    if name == "class":
        return _font_class.fullmatch(value) is not None
    return (
        name in _ALLOWED_ATTRIBUTES
        and _safe_value.fullmatch(value) is not None
        and not _huge_length.search(value)
    )


def _is_safe_mathml(mathml: str) -> bool:
    root = ElementTree.fromstring(
        _html_entity.sub(lambda entity: unescape(entity[0]), mathml)
    )
    return root.tag == "math" and all(
        element.tag in _ALLOWED_TAGS
        and all(_is_safe_attribute(*item) for item in element.items())
        for element in root.iter()
    )


def _render_formula(formula: Formula, source: str) -> str:
    """Convert a formula to MathML, or return its escaped source if that fails."""
    if (
        len(formula.latex) <= _MAX_FORMULA_LENGTH
        and _nesting(formula.latex) <= _MAX_FORMULA_NESTING
        and not _macro_definition.search(formula.latex)
    ):
        try:
            mathml = _converter.convert_with_local_state(
                formula.latex, displaystyle=formula.display
            )
            if _is_safe_mathml(mathml):
                return mathml
        except Exception:  # A bad formula must never cost the user the answer.
            logger.debug("Formula could not be rendered", exc_info=True)
    return escapeHtml(source)


def _inline_formula(state: StateInline, silent: bool) -> bool:
    if state.src[state.pos] not in "$\\":
        return False
    formula = _find_formula(state.src, state.pos)
    if formula is None or formula.end > state.posMax:
        return False
    if not silent:
        token = state.push("formula_inline", "math", 0)
        token.content = state.src[state.pos : formula.end]
        token.meta["formula"] = formula
    state.pos = formula.end
    return True


def _block_formula(
    state: StateBlock, start_line: int, end_line: int, silent: bool
) -> bool:
    """Match a display formula on lines of its own.

    Without this rule, lines such as "- x" or "= y" would become lists or headings.
    """
    if state.is_code_block(start_line):
        return False
    first = state.bMarks[start_line] + state.tShift[start_line]
    if state.src[first : first + 2] not in ("$$", r"\["):
        return False

    # Search once over all candidate lines: searching again for every line would
    # take seconds on an answer with thousands of unclosed delimiters.
    lines: list[str] = []
    length = 0
    for line in range(start_line, end_line):
        if state.sCount[line] < state.blkIndent and not state.isEmpty(line):
            break
        begin = state.bMarks[line] + state.tShift[line]
        lines.append(state.src[begin : state.eMarks[line]].rstrip())
        length += len(lines[-1]) + 1
        if length > _MAX_FORMULA_LENGTH + 10:
            break
    source = "\n".join(lines)
    formula = _find_formula(source, 0)
    if formula is None:
        return False
    if source[formula.end :].partition("\n")[0]:
        return False  # Text follows, so this is an inline formula in a paragraph.
    source = source[: formula.end]
    next_line = start_line + source.count("\n") + 1

    if not silent:
        token = state.push("formula_block", "math", 0)
        token.block = True
        token.content = source
        token.map = [start_line, next_line]
        token.meta["formula"] = formula
        state.line = next_line
    return True


def _render_inline_token(self, tokens, idx, options, env) -> str:
    return _render_formula(tokens[idx].meta["formula"], tokens[idx].content)


def _render_block_token(self, tokens, idx, options, env) -> str:
    return f"<p>{_render_inline_token(self, tokens, idx, options, env)}</p>\n"


_markdown = MarkdownIt("commonmark", {"html": False, "breaks": True})
_markdown.inline.ruler.before("escape", "formula", _inline_formula)
_markdown.block.ruler.before(
    "fence",
    "formula",
    _block_formula,
    {"alt": ["paragraph", "reference", "blockquote", "list"]},
)
_markdown.add_render_rule("formula_inline", _render_inline_token)
_markdown.add_render_rule("formula_block", _render_block_token)


def _protected_spans(text: str) -> list[tuple[int, int]]:
    """Find the formulas and code that list repair must leave alone."""
    spans = []
    position = 0
    while match := _protected_start.search(text, position):
        start, position = match.span()
        if match[0][0] == "`":
            closer = re.compile(rf"(?<!`){match[0]}(?!`)").search(text, position)
            # Inline code, unlike a fence, ends with its paragraph.
            if closer and (
                len(match[0]) >= 3
                or not _blank_line.search(text, position, closer.start())
            ):
                position = closer.end()
                spans.append((start, position))
        elif formula := _find_formula(text, start):
            position = formula.end
            spans.append((start, position))
    return spans


def _sub_outside_spans(pattern: re.Pattern[str], replacement: str, text: str) -> str:
    spans = iter(_protected_spans(text))
    span = next(spans, None)

    def replace(match: re.Match[str]) -> str:
        nonlocal span
        while span and span[1] <= match.start():
            span = next(spans, None)
        return match[0] if span and span[0] <= match.start() else replacement

    return pattern.sub(replace, text)


def normalize_markdown(text: str) -> str:
    """Repair list markers that models occasionally place inside paragraphs."""
    text = _sub_outside_spans(_inline_bullet, "\n\n- ", text)
    return _sub_outside_spans(_inline_number, "\n\n", text)


def render_markdown(text: str) -> str:
    return _markdown.render(normalize_markdown(text))
