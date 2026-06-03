from src.misra_checker import check_source


def test_clean_code_passes():
    code = """\
typedef unsigned char uint8;
static uint8 add(uint8 a, uint8 b)
{
    return (uint8)(a + b);
}
"""
    rep = check_source(code)
    # the helper above is deliberately simple; assert no goto/assignment/octal
    rules = {f.rule for f in rep.findings}
    assert "15.1" not in rules
    assert "13.4" not in rules
    assert "7.1" not in rules


def test_goto_flagged():
    code = """\
void f(void)
{
    goto end;
end:
    return;
}
"""
    rep = check_source(code)
    assert not rep.compliant
    assert any(f.rule == "15.1" for f in rep.findings)


def test_assignment_in_condition_flagged():
    code = """\
void f(int x)
{
    if (x = 3) {
        x = x + 1;
    }
}
"""
    rep = check_source(code)
    assert any(f.rule == "13.4" for f in rep.findings)


def test_octal_constant_flagged():
    code = """\
int v(void)
{
    int y = 017;
    return y;
}
"""
    rep = check_source(code)
    assert any(f.rule == "7.1" for f in rep.findings)


def test_report_serializes():
    rep = check_source("void f(void) { goto x; x: return; }")
    d = rep.as_dict()
    assert "engine" in d and "violation_count" in d and "findings" in d
    assert d["compliant"] is False
