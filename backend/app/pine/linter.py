"""Rule-based Pine Script v6 linter.

Not a full parser: a curated set of checks targeting the mistakes that
actually occur in generated Pine — legacy v4/v5 API usage, missing version
pragma, unbalanced delimiters, plot calls in local scope, reassignment of
undeclared variables. Heuristic checks that can false-positive are emitted
as warnings, hard compile errors as errors.
"""

import re
from dataclasses import asdict, dataclass

SEVERITY_ERROR = "error"
SEVERITY_WARNING = "warning"

# Legacy bare function -> v6 namespaced replacement. Flagged only in call
# position (`name(`) and only when not already preceded by a dot.
LEGACY_TA_FUNCS = {
    "sma": "ta.sma", "ema": "ta.ema", "wma": "ta.wma", "vwma": "ta.vwma",
    "rma": "ta.rma", "hma": "ta.hma", "rsi": "ta.rsi", "atr": "ta.atr",
    "macd": "ta.macd", "stoch": "ta.stoch", "cci": "ta.cci", "mom": "ta.mom",
    "roc": "ta.roc", "tr": "ta.tr", "sar": "ta.sar", "obv": "ta.obv",
    "vwap": "ta.vwap", "crossover": "ta.crossover", "crossunder": "ta.crossunder",
    "cross": "ta.cross", "highest": "ta.highest", "lowest": "ta.lowest",
    "highestbars": "ta.highestbars", "lowestbars": "ta.lowestbars",
    "change": "ta.change", "stdev": "ta.stdev", "variance": "ta.variance",
    "correlation": "ta.correlation", "linreg": "ta.linreg", "median": "ta.median",
    "mode": "ta.mode", "cum": "ta.cum", "valuewhen": "ta.valuewhen",
    "barssince": "ta.barssince", "pivothigh": "ta.pivothigh",
    "pivotlow": "ta.pivotlow", "rising": "ta.rising", "falling": "ta.falling",
    "bb": "ta.bb", "bbw": "ta.bbw", "kc": "ta.kc", "kcw": "ta.kcw",
    "dmi": "ta.dmi", "supertrend": "ta.supertrend", "wpr": "ta.wpr",
    "mfi": "ta.mfi", "cog": "ta.cog", "dev": "ta.dev",
    "percentrank": "ta.percentrank",
}

LEGACY_OTHER_FUNCS = {
    "study": "indicator",
    "security": "request.security",
    "financial": "request.financial",
    "quandl": "request.quandl",
    "tostring": "str.tostring",
    "tonumber": "str.tonumber",
    "iff": "a ternary expression (cond ? x : y)",
    "pow": "math.pow", "abs": "math.abs", "sqrt": "math.sqrt",
    "floor": "math.floor", "ceil": "math.ceil", "round": "math.round",
    "exp": "math.exp", "log": "math.log", "log10": "math.log10",
    "sign": "math.sign", "avg": "math.avg", "sum": "math.sum",
    "min": "math.min", "max": "math.max", "random": "math.random",
}

# Functions that must be called from global scope (compile error otherwise).
GLOBAL_ONLY_FUNCS = (
    "plot", "plotshape", "plotchar", "plotcandle", "plotbar", "plotarrow",
    "bgcolor", "barcolor", "fill", "hline", "alertcondition", "indicator",
    "strategy", "library",
)

DECLARATION_RX = re.compile(r"^(indicator|strategy|library)\s*\(")
VERSION_RX = re.compile(r"^//@version=(\d+)")
# `name := ...` reassignment
REASSIGN_RX = re.compile(r"(?<![<>!=:])\b([a-zA-Z_]\w*)\s*:=")
# declarations: `var x =`, `x =`, `float x = na`, tuple `[a, b] =`, for-vars, params
DECL_RX = re.compile(
    r"^\s*(?:var\s+|varip\s+)?(?:(?:int|float|bool|color|string|line|label|box|table"
    r"|array<[\w.<>]+>|matrix<[\w.<>]+>|map<[\w.,<> ]+>)\s+)?([a-zA-Z_]\w*)\s*=(?![=>])"
)
TUPLE_DECL_RX = re.compile(r"^\s*\[([^\]]+)\]\s*=(?!=)")
FOR_DECL_RX = re.compile(r"^\s*for\s+(?:\[([^\]]+)\]|([a-zA-Z_]\w*))\s*(?:=|in)")
FUNC_DEF_RX = re.compile(r"^\s*(?:export\s+)?(?:method\s+)?([a-zA-Z_]\w*)\s*\(([^)]*)\)\s*=>")

# A previous line ending in one of these means the current line is a
# continuation, not a new local-scope statement.
CONTINUATION_TAIL = ("(", "[", "{", ",", "+", "-", "*", "/", "%", "?", ":", "=>", "=",
                     "and", "or", "not")


@dataclass(frozen=True)
class LintIssue:
    line: int  # 1-based
    severity: str
    code: str
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


def _strip_strings_and_comments(line: str) -> tuple[str, bool]:
    """Blank out string contents and drop // comments. Returns (cleaned,
    has_unclosed_string). Keeps quotes so call-position regexes stay aligned."""
    out: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote is not None:
            if ch == "\\" and i + 1 < len(line):
                out.append("  ")
                i += 2
                continue
            if ch == quote:
                quote = None
                out.append(ch)
            else:
                out.append(" ")
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < len(line) and line[i + 1] == "/":
            break
        out.append(ch)
        i += 1
    return "".join(out), quote is not None


def _collect_declared_names(cleaned_lines: list[str]) -> set[str]:
    declared: set[str] = set()
    for line in cleaned_lines:
        m = DECL_RX.match(line)
        if m:
            declared.add(m.group(1))
        m = TUPLE_DECL_RX.match(line)
        if m:
            declared.update(n.strip() for n in m.group(1).split(",") if n.strip())
        m = FOR_DECL_RX.match(line)
        if m:
            if m.group(1):
                declared.update(n.strip() for n in m.group(1).split(",") if n.strip())
            elif m.group(2):
                declared.add(m.group(2))
        m = FUNC_DEF_RX.match(line)
        if m:
            declared.add(m.group(1))
            for param in m.group(2).split(","):
                param = param.strip()
                if not param:
                    continue
                # `simple int length = 14` / `series float src` / `x`
                name = param.split("=")[0].strip().split()[-1]
                if re.fullmatch(r"[a-zA-Z_]\w*", name):
                    declared.add(name)
    return declared


def _is_call_position(cleaned: str, match: re.Match) -> bool:
    """True when the matched word is a bare call: `name(` not preceded by `.`
    or part of a longer identifier."""
    start = match.start()
    if start > 0 and (cleaned[start - 1] == "." or cleaned[start - 1].isalnum()
                      or cleaned[start - 1] == "_"):
        return False
    rest = cleaned[match.end():]
    return rest.startswith("(")


def _check_legacy(cleaned: str, lineno: int, issues: list[LintIssue]) -> None:
    for name, replacement in {**LEGACY_TA_FUNCS, **LEGACY_OTHER_FUNCS}.items():
        for m in re.finditer(rf"\b{name}\b", cleaned):
            if not _is_call_position(cleaned, m):
                continue
            issues.append(
                LintIssue(
                    lineno,
                    SEVERITY_ERROR,
                    "PINE-LEGACY",
                    f"`{name}()` is Pine v4/v5 — use `{replacement}` in v6",
                )
            )


def _ends_with_continuation(cleaned: str) -> bool:
    tail = cleaned.rstrip()
    if not tail:
        return False
    return any(tail.endswith(t) for t in CONTINUATION_TAIL)


def lint(source: str) -> list[LintIssue]:
    issues: list[LintIssue] = []
    raw_lines = source.splitlines()

    cleaned_lines: list[str] = []
    for lineno, raw in enumerate(raw_lines, 1):
        cleaned, unclosed = _strip_strings_and_comments(raw)
        cleaned_lines.append(cleaned)
        if unclosed:
            issues.append(
                LintIssue(lineno, SEVERITY_ERROR, "PINE-STRING", "unclosed string literal")
            )

    # ── version pragma ──
    version: int | None = None
    first_code_line = None
    for lineno, raw in enumerate(raw_lines, 1):
        stripped = raw.strip()
        if not stripped:
            continue
        m = VERSION_RX.match(stripped)
        if m:
            version = int(m.group(1))
            break
        if stripped.startswith("//"):
            continue
        first_code_line = lineno
        break
    if version is None:
        issues.append(
            LintIssue(
                first_code_line or 1,
                SEVERITY_ERROR,
                "PINE-VERSION",
                "missing `//@version=6` pragma (must precede any code)",
            )
        )
    elif version != 6:
        issues.append(
            LintIssue(
                1, SEVERITY_ERROR, "PINE-VERSION",
                f"script targets Pine v{version} — write `//@version=6`",
            )
        )

    # ── declaration statement ──
    declarations = [
        (lineno, m.group(1))
        for lineno, cleaned in enumerate(cleaned_lines, 1)
        if not cleaned[:1] in (" ", "\t") and (m := DECLARATION_RX.match(cleaned.strip()))
    ]
    if not declarations:
        issues.append(
            LintIssue(
                1, SEVERITY_ERROR, "PINE-DECL",
                "no indicator()/strategy()/library() declaration found",
            )
        )
    elif len(declarations) > 1:
        issues.append(
            LintIssue(
                declarations[1][0], SEVERITY_ERROR, "PINE-DECL",
                "multiple script declarations — a script has exactly one of "
                "indicator()/strategy()/library()",
            )
        )
    script_kind = declarations[0][1] if declarations else None

    # ── delimiter balance across the file ──
    depth = {"(": 0, "[": 0, "{": 0}
    closer = {")": "(", "]": "[", "}": "{"}
    for lineno, cleaned in enumerate(cleaned_lines, 1):
        for ch in cleaned:
            if ch in depth:
                depth[ch] += 1
            elif ch in closer:
                depth[closer[ch]] -= 1
                if depth[closer[ch]] < 0:
                    issues.append(
                        LintIssue(lineno, SEVERITY_ERROR, "PINE-BALANCE", f"unmatched `{ch}`")
                    )
                    depth[closer[ch]] = 0
    for opener, count in depth.items():
        if count > 0:
            issues.append(
                LintIssue(
                    len(raw_lines) or 1, SEVERITY_ERROR, "PINE-BALANCE",
                    f"{count} unclosed `{opener}` at end of file",
                )
            )

    declared = _collect_declared_names(cleaned_lines)

    prev_cleaned = ""
    for lineno, cleaned in enumerate(cleaned_lines, 1):
        stripped = cleaned.strip()
        if not stripped:
            continue

        _check_legacy(cleaned, lineno, issues)

        if stripped.rstrip().endswith(";"):
            issues.append(
                LintIssue(
                    lineno, SEVERITY_ERROR, "PINE-SYNTAX",
                    "Pine statements don't end with `;`",
                )
            )

        # global-scope-only calls appearing in local scope
        is_indented = cleaned[:1] in (" ", "\t")
        is_continuation = _ends_with_continuation(prev_cleaned)
        if is_indented and not is_continuation:
            for fn in GLOBAL_ONLY_FUNCS:
                if re.match(rf"{fn}\s*\(", stripped):
                    issues.append(
                        LintIssue(
                            lineno, SEVERITY_ERROR, "PINE-SCOPE",
                            f"`{fn}()` must be called from global scope — compute a "
                            "conditional series instead and pass it to the call",
                        )
                    )

        # strategy.* orders inside an indicator script
        if script_kind == "indicator" and re.search(
            r"\bstrategy\.(entry|exit|close|order|cancel|close_all)\s*\(", cleaned
        ):
            issues.append(
                LintIssue(
                    lineno, SEVERITY_ERROR, "PINE-KIND",
                    "strategy.* order functions require a strategy() declaration",
                )
            )

        # := on names never declared
        for m in REASSIGN_RX.finditer(cleaned):
            name = m.group(1)
            if name not in declared:
                issues.append(
                    LintIssue(
                        lineno, SEVERITY_ERROR, "PINE-UNDECLARED",
                        f"`{name} := …` but `{name}` is never declared — declare it "
                        f"first (`var float {name} = na` or `{name} = …`)",
                    )
                )

        # repainting request.security
        if "request.security(" in cleaned and "lookahead" not in cleaned and "[1]" not in cleaned:
            issues.append(
                LintIssue(
                    lineno, SEVERITY_WARNING, "PINE-REPAINT",
                    "request.security() without `[1]` offset + `lookahead=barmerge."
                    "lookahead_on` repaints on historical bars — use the non-repainting "
                    "idiom for signals",
                )
            )

        # na compared with == / !=
        if re.search(r"[=!]=\s*na\b|\bna\s*[=!]=", cleaned):
            issues.append(
                LintIssue(
                    lineno, SEVERITY_WARNING, "PINE-NA",
                    "comparing with `== na` doesn't work — use `na(x)` / `not na(x)`",
                )
            )

        prev_cleaned = cleaned

    issues.sort(key=lambda i: (i.line, i.code))
    return issues
