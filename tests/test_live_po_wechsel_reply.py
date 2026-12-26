"""Opt-in-Live-Test für die vollständige PO-Wechsel-Antwortpipeline.

Der Test verwendet bewusst keine Mocks. Er ruft das konfigurierte lokale LLM,
das OKF-Bundle, den persistenten Vektor-/BM25-Index und die konfigurierte
Webquelle auf. Er ist deshalb nur als explizit aktivierter Windows-Live-Test
geeignet.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from email_classifier.controller import EmailController
from mcp_university.config import get_config
from mcp_university.utils.process_trace import ProcessTrace


pytestmark = pytest.mark.skipif(
    sys.platform != "win32"
    or os.environ.get("MCP_UNIVERSITY_RUN_LIVE_WINDOWS_TESTS") != "1",
    reason=(
        "Opt-in-Live-Test: nur lokal unter Windows mit "
        "MCP_UNIVERSITY_RUN_LIVE_WINDOWS_TESTS=1 ausführen."
    ),
)


MAIL_SUBJECT = "Was muss ich machen, um die Prüfungsordnung zu wechseln?"
MAIL_BODY = """Guten Tag,

was muss ich machen um die Prüfungsordnung zu wechseln?

Viele Grüße
Max Mustermann
"""


def _create_synthetic_msg(tmp_path: Path) -> Path:
    """Erzeugt eine echte Outlook-MSG-Datei für die PO-Wechsel-Anfrage.

    Args:
        tmp_path: Temporärer pytest-Ordner.

    Returns:
        Path: Pfad zur erzeugten Outlook-MSG-Datei.

    Raises:
        AssertionError: Wenn Outlook COM keine MSG-Datei erzeugen kann.
    """
    message_path = tmp_path / "po_wechsel_live_test.msg"
    creation_script = """
import sys
import win32com.client

outlook = win32com.client.Dispatch('Outlook.Application')
message = outlook.CreateItem(0)
message.To = 'daniel.gaida@th-koeln.de'
message.Subject = sys.argv[2]
message.Body = sys.argv[3]
message.SaveAs(sys.argv[1], 3)
"""
    try:
        subprocess.run(
            [sys.executable, "-c", creation_script, str(message_path), MAIL_SUBJECT, MAIL_BODY],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except Exception as exc:
        pytest.fail(f"Outlook COM konnte die Live-MSG nicht erzeugen: {exc}")
    assert message_path.is_file(), f"Outlook hat keine MSG-Datei erzeugt: {message_path}"
    return message_path


def _live_mail_path(tmp_path: Path) -> Path:
    """Lädt eine optionale vorhandene MSG oder erzeugt eine Testmail.

    Args:
        tmp_path: Temporärer pytest-Ordner.

    Returns:
        Path: Vorhandene oder neu erzeugte Outlook-MSG-Datei.
    """
    configured_path = os.environ.get("MCP_UNIVERSITY_LIVE_MAIL_PATH")
    if configured_path:
        mail_path = Path(configured_path)
        assert mail_path.is_file(), f"Live-Mail fehlt: {mail_path}"
        assert mail_path.suffix.lower() == ".msg", "Der Live-Test benötigt eine Outlook-.msg-Datei."
        return mail_path
    return _create_synthetic_msg(tmp_path)


def test_live_po_wechsel_reply_uses_llm_okf_vector_database_and_web(
    tmp_path: Path,
) -> None:
    """Beantwortet die PO-Wechsel-Mail mit allen konfigurierten Quellen real.

    Args:
        tmp_path: Temporärer Ordner für die synthetische Eingangsmail.

    Returns:
        None
    """
    config = get_config()
    assert config.llm.base_url, "Für den Live-Test muss ein LLM-Endpunkt konfiguriert sein."
    assert not str(config.llm.base_url).startswith(("https://", "http://api.")), (
        "Der Live-Test darf kein Cloud-LLM verwenden."
    )

    mail_path = _live_mail_path(tmp_path)
    controller = EmailController(use_action_classifier=False)
    email_class = "PAV_PO-Wechsel"

    trace = ProcessTrace(
        storage_dir=config.data_dir / "process_traces",
        mail_path=mail_path,
        mail_data={
            "email_class": email_class,
            "subject": MAIL_SUBJECT,
            "test": "live_po_wechsel_reply",
        },
    )
    controller.set_process_trace(trace)
    print(f"[LIVE] Prozess-Trace: {trace.path}", flush=True)

    assert email_class in controller.memory_paths
    assert email_class in controller.class_to_memory_index

    okf_path = controller._resolve_okf_path(email_class)
    assert okf_path is not None and okf_path.is_dir(), f"OKF-Bundle fehlt: {okf_path}"
    assert (okf_path / "index.md").is_file(), f"OKF index.md fehlt: {okf_path}"
    assert list((okf_path / "concepts").glob("*.md")), f"OKF-Konzepte fehlen: {okf_path}"

    memory_index = config.data_dir / "memory" / controller.class_to_memory_index[email_class]
    assert memory_index.is_dir(), f"Vektordatenbank fehlt: {memory_index}"

    print("[LIVE] Erzwinge Abruf der konfigurierten PO-Wechsel-Webquelle ...", flush=True)
    web_data = controller.web_crawler_manager.crawl_and_cache(email_class, force=True)
    assert web_data is not None
    assert web_data.get("pages") or web_data.get("pdfs")

    try:
        subject, reply, attach = controller.generate_reply(
            mail_path=mail_path,
            email_class=email_class,
            action_idx=0,
            sender_name="Max Mustermann",
            sender_email="max.mustermann@example.org",
            honorific="Sie",
        )
    except Exception as exc:
        trace.finish("failed", {"error": str(exc)})
        raise
    trace.finish(
        "completed",
        {"subject": subject, "reply": reply, "attach": attach},
    )

    print(f"[LIVE] Betreff: {subject}", flush=True)
    print("[LIVE] Antwort:\n" + reply, flush=True)
    assert subject
    assert reply
    assert isinstance(attach, bool)
    assert any(term.lower() in reply.lower() for term in ("prüfungsordnung", "wechsel"))

    node_ids = {node["id"] for node in trace.data["nodes"]}
    assert "llm" in node_ids, "Der echte LLM-Schritt wurde nicht protokolliert."
    assert "okf" in node_ids, "Der OKF-Schritt wurde nicht protokolliert."
    assert "memory" in node_ids, "Die Vektordatenbank wurde nicht protokolliert."
    assert "web" in node_ids, "Die Webquelle wurde nicht protokolliert."
