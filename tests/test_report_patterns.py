from mermaiddiagramsaiagent.report.patterns import has_check_before_decision


def test_check_step_straight_into_decision() -> None:
    code = "flowchart TD\n A[Wyślij e-mail] --> B[Sprawdź, czy e-mail został odebrany]\n B --> C{Czy odebrany?}"
    assert has_check_before_decision(code)


def test_decision_without_check_step() -> None:
    code = "flowchart TD\n A[Wyślij e-mail] --> C{Czy e-mail został odebrany?}\n C -->|Tak| D[Zakończ]"
    assert not has_check_before_decision(code)


def test_check_step_not_followed_by_decision() -> None:
    code = "flowchart TD\n A[Sprawdź dokumenty] --> B[Podpisz umowę]"
    assert not has_check_before_decision(code)


def test_check_step_inside_decision_label_does_not_count() -> None:
    code = "flowchart TD\n A[Zbierz dane] --> B{Sprawdź, czy dane są pełne}"
    assert not has_check_before_decision(code)


def test_not_a_flowchart() -> None:
    assert not has_check_before_decision("sequenceDiagram\n A->>B: Sprawdź")
    assert not has_check_before_decision("")
