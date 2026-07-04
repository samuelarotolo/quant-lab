"""Unit tests for the rule-based Pine v6 linter."""

from app.pine.linter import lint

CLEAN_STRATEGY = """\
//@version=6
strategy("SMA Cross", overlay=true, commission_type=strategy.commission.percent,
     commission_value=0.05, slippage=2)

fastLen = input.int(20, "Fast length", minval=1)
slowLen = input.int(50, "Slow length", minval=1)

fastMa = ta.sma(close, fastLen)
slowMa = ta.sma(close, slowLen)

longSignal = ta.crossover(fastMa, slowMa)
exitSignal = ta.crossunder(fastMa, slowMa)

if longSignal
    strategy.entry("long", strategy.long)
if exitSignal
    strategy.close("long")

plot(fastMa, "fast", color=color.new(color.teal, 0))
plot(slowMa, "slow", color=color.new(color.orange, 0))
"""


def codes(source: str) -> set[str]:
    return {issue.code for issue in lint(source)}


def errors(source: str) -> list:
    return [i for i in lint(source) if i.severity == "error"]


class TestCleanScript:
    def test_clean_v6_strategy_has_no_errors(self):
        assert errors(CLEAN_STRATEGY) == []

    def test_empty_file_flags_version_and_declaration(self):
        found = codes("")
        assert "PINE-VERSION" in found
        assert "PINE-DECL" in found


class TestVersionPragma:
    def test_v5_pragma_flagged(self):
        src = '//@version=5\nindicator("x")\n'
        issues = [i for i in lint(src) if i.code == "PINE-VERSION"]
        assert len(issues) == 1
        assert "v5" in issues[0].message

    def test_missing_pragma_flagged(self):
        assert "PINE-VERSION" in codes('indicator("x")\n')

    def test_comment_before_pragma_ok(self):
        src = '// my script\n//@version=6\nindicator("x")\n'
        assert "PINE-VERSION" not in codes(src)


class TestLegacyApi:
    def test_bare_sma_flagged_with_replacement(self):
        src = '//@version=6\nindicator("x")\nm = sma(close, 20)\nplot(m)\n'
        issues = [i for i in lint(src) if i.code == "PINE-LEGACY"]
        assert len(issues) == 1
        assert "ta.sma" in issues[0].message
        assert issues[0].line == 3

    def test_namespaced_ta_sma_not_flagged(self):
        src = '//@version=6\nindicator("x")\nm = ta.sma(close, 20)\nplot(m)\n'
        assert "PINE-LEGACY" not in codes(src)

    def test_study_flagged(self):
        assert "PINE-LEGACY" in codes('//@version=6\nstudy("x")\n')

    def test_bare_security_flagged_but_request_security_not(self):
        legacy = '//@version=6\nindicator("x")\nd = security(syminfo.tickerid, "D", close)\n'
        assert "PINE-LEGACY" in codes(legacy)
        modern = (
            '//@version=6\nindicator("x")\n'
            'd = request.security(syminfo.tickerid, "D", close[1], '
            "lookahead=barmerge.lookahead_on)\n"
        )
        assert "PINE-LEGACY" not in codes(modern)

    def test_word_in_variable_name_not_flagged(self):
        src = '//@version=6\nindicator("x")\nsmaValue = ta.sma(close, 5)\nplot(smaValue)\n'
        assert "PINE-LEGACY" not in codes(src)

    def test_legacy_name_inside_string_not_flagged(self):
        src = '//@version=6\nindicator("uses sma(20) label")\n'
        assert "PINE-LEGACY" not in codes(src)


class TestBalance:
    def test_unclosed_paren_flagged(self):
        src = '//@version=6\nindicator("x")\nm = ta.sma(close, 20\nplot(m)\n'
        assert "PINE-BALANCE" in codes(src)

    def test_extra_closer_flagged(self):
        src = '//@version=6\nindicator("x")\nm = ta.sma(close, 20))\n'
        assert "PINE-BALANCE" in codes(src)


class TestScope:
    def test_plot_inside_if_flagged(self):
        src = '//@version=6\nindicator("x")\nif close > open\n    plot(close)\n'
        issues = [i for i in lint(src) if i.code == "PINE-SCOPE"]
        assert len(issues) == 1
        assert issues[0].line == 4

    def test_indented_continuation_arg_not_flagged(self):
        # plot(...) split across lines: the indented tail is a continuation.
        src = (
            '//@version=6\nindicator("x")\n'
            "plot(close,\n     color=color.new(color.red, 0))\n"
        )
        assert "PINE-SCOPE" not in codes(src)


class TestKindAndDeclarations:
    def test_strategy_call_in_indicator_flagged(self):
        src = (
            '//@version=6\nindicator("x")\n'
            'if close > open\n    strategy.entry("l", strategy.long)\n'
        )
        assert "PINE-KIND" in codes(src)

    def test_double_declaration_flagged(self):
        src = '//@version=6\nindicator("x")\nstrategy("y")\n'
        assert "PINE-DECL" in codes(src)


class TestUndeclaredAssign:
    def test_reassign_undeclared_flagged(self):
        src = '//@version=6\nindicator("x")\nif close > open\n    trailStop := high\n'
        assert "PINE-UNDECLARED" in codes(src)

    def test_reassign_declared_var_ok(self):
        src = (
            '//@version=6\nindicator("x")\nvar float trailStop = na\n'
            "if close > open\n    trailStop := high\n"
        )
        assert "PINE-UNDECLARED" not in codes(src)

    def test_for_loop_and_function_params_count_as_declared(self):
        src = (
            '//@version=6\nindicator("x")\n'
            "f(acc, x) =>\n    acc := acc + x\n    acc\n"
            "total = 0.0\nfor i = 0 to 9\n    total := total + close[i]\nplot(total)\n"
        )
        assert "PINE-UNDECLARED" not in codes(src)


class TestWarnings:
    def test_repainting_security_warned(self):
        src = (
            '//@version=6\nindicator("x")\n'
            'd = request.security(syminfo.tickerid, "D", close)\nplot(d)\n'
        )
        issues = [i for i in lint(src) if i.code == "PINE-REPAINT"]
        assert len(issues) == 1
        assert issues[0].severity == "warning"

    def test_na_equality_warned(self):
        src = '//@version=6\nindicator("x")\nb = close == na\nplot(b ? 1 : 0)\n'
        assert "PINE-NA" in codes(src)

    def test_semicolon_flagged(self):
        src = '//@version=6\nindicator("x")\nm = ta.sma(close, 5);\nplot(m)\n'
        assert "PINE-SYNTAX" in codes(src)
