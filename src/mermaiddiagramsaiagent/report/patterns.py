"""Structural patterns counted in the stage reports."""

from mermaiddiagramsaiagent.eval.flowchart import ParseError, parse_flowchart

CHECK_PREFIX = "sprawdź"


def has_check_before_decision(code: str) -> bool:
    """True if a flowchart has a step labelled "Sprawdź …" with an edge straight into a decision (rhombus).

    Example: `B[Sprawdź, czy e-mail został odebrany] --> C{Czy e-mail został odebrany?}`.
    Code that is not a flowchart, or does not parse, has no such step.
    """
    try:
        chart = parse_flowchart(code)
    except ParseError:
        return False
    for edge in chart.edges:
        source, target = chart.nodes.get(edge.src), chart.nodes.get(edge.dst)
        if source and target and target.shape == "rhombus" and source.label.lower().startswith(CHECK_PREFIX):
            return True
    return False
