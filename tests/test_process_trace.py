"""Tests für persistente Prozess-Traces der E-Mail-Antwortgenerierung."""

from pathlib import Path

from mcp_university.utils.process_trace import ProcessTrace, load_process_traces


def test_process_trace_persists_nodes_edges_and_result(tmp_path: Path) -> None:
    """Persistiert einen vollständigen Lauf und lädt ihn unverändert erneut.

    Args:
        tmp_path: Temporäres Trace-Verzeichnis.

    Returns:
        None
    """
    trace = ProcessTrace(tmp_path, Path("mail.msg"), {"class": "BachelorThesis"})
    trace.node("input", "Eingangsmail", "completed", {"body": "Frage"})
    trace.node("llm", "LLM", "completed", {"response": "Antwort"})
    trace.edge("input", "llm", "Prompt", {"question": "Frage"})
    trace.finish("completed", {"draft": "Antwort"})

    loaded = load_process_traces(tmp_path)

    assert len(loaded) == 1
    assert loaded[0]["status"] == "completed"
    assert loaded[0]["result"] == {"draft": "Antwort"}
    assert loaded[0]["nodes"][0]["data"] == {"body": "Frage"}
    assert loaded[0]["edges"][0]["data"] == {"question": "Frage"}


def test_process_trace_reuses_running_tool_node(tmp_path: Path) -> None:
    """Aktualisiert einen Tool-Knoten mit seinem späteren Ergebnis.

    Args:
        tmp_path: Temporäres Trace-Verzeichnis.

    Returns:
        None
    """
    trace = ProcessTrace(tmp_path, Path("mail.msg"))
    trace.node("llm", "LLM", "running")
    trace.tool("read_file", {"path": "data/appointments.md"})
    trace.tool("read_file", {"path": "data/appointments.md"}, result="Kalenderinhalt")

    snapshot = trace.snapshot()
    tool_nodes = [node for node in snapshot["nodes"] if node["id"].startswith("tool_")]

    assert len(tool_nodes) == 1
    assert tool_nodes[0]["status"] == "completed"
    assert tool_nodes[0]["data"]["result"] == "Kalenderinhalt"


def test_load_process_traces_skips_invalid_json(tmp_path: Path) -> None:
    """Überspringt beschädigte Trace-Dateien ohne den Verlauf zu blockieren.

    Args:
        tmp_path: Temporäres Trace-Verzeichnis.

    Returns:
        None
    """
    (tmp_path / "invalid.json").write_text("{", encoding="utf-8")
    valid_trace = ProcessTrace(tmp_path, Path("valid.msg"))
    valid_trace.finish()

    loaded = load_process_traces(tmp_path)

    assert len(loaded) == 1
    assert loaded[0]["mail_name"] == "valid.msg"
