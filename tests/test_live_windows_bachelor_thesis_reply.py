"""Opt-in-Live-Test für die vollständige Bachelorarbeits-Antwortpipeline.

Dieser Test verwendet absichtlich keine Mocks. Er benötigt unter Windows ein
lokales LLM, das trainierte Klassifikationsmodell, den lokalen Memory-Index und
Internetzugriff. Deshalb ist er zusätzlich über eine Umgebungsvariable geschützt.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from email_classifier.engine import EmailClassifier
from email_classifier.controller import EmailController
from mcp_university.config import get_config
from mcp_university.utils.process_trace import ProcessTrace


pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or os.environ.get("MCP_UNIVERSITY_RUN_LIVE_WINDOWS_TESTS") != "1",
    reason=(
        "Opt-in-Live-Test: nur lokal unter Windows mit "
        "MCP_UNIVERSITY_RUN_LIVE_WINDOWS_TESTS=1 ausführen."
    ),
)


INCOMING_MAIL = """Sehr geehrter Prof. Dr. Gaida,
können Sie mir bitte mitteilen nach welchen Kriterien Sie eine Bachelorarbeit bewerten?
Mit freundlichen Grüßen,
Max Mustermann"""


def _live_classifier_model() -> Path:
    """Ermittelt das Transformer-Modell für den Live-Test.

    Returns:
        Path: Pfad zu ``data/email_classifier_transformer.pkl``.

    Raises:
        AssertionError: Wenn das Transformer-Modell fehlt.
    """
    project_root = Path(__file__).resolve().parent.parent
    model_path = project_root / "data" / "email_classifier_transformer.pkl"
    if model_path.exists():
        return model_path
    raise AssertionError(
        "Das konfigurierte Transformer-Modell fehlt: "
        f"{model_path}"
    )


def _create_synthetic_msg(tmp_path: Path) -> Path:
    """Erzeugt eine echte Outlook-``.msg``-Datei mit der Beispielanfrage.

    Die Datei wird über Outlook COM als OLE2-Container gespeichert. Sie wird
    nicht gesendet und verbleibt ausschließlich im pytest-Tempordner.

    Args:
        tmp_path: Temporärer pytest-Ordner.

    Returns:
        Path: Pfad zur erzeugten Outlook-MSG-Datei.

    Raises:
        AssertionError: Wenn Outlook COM nicht verfügbar ist.
    """
    message_path = tmp_path / "synthetic_bachelor_thesis_request.msg"
    creation_script = """
import sys
import win32com.client

outlook = win32com.client.Dispatch('Outlook.Application')
message = outlook.CreateItem(0)
message.To = 'daniel.gaida@th-koeln.de'
message.Subject = 'Bewertungskriterien für eine Bachelorarbeit'
message.Body = '''Sehr geehrter Prof. Dr. Gaida,
können Sie mir bitte mitteilen nach welchen Kriterien Sie eine Bachelorarbeit bewerten?
Mit freundlichen Grüßen,
Max Mustermann'''
message.SaveAs(sys.argv[1], 3)
"""
    print("[LIVE] Erzeuge synthetische Outlook-MSG-Datei über Outlook COM ...", flush=True)
    try:
        subprocess.run(
            [sys.executable, "-c", creation_script, str(message_path)],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except Exception as exc:
        print(f"[LIVE] Outlook COM nicht verfügbar: {exc}", flush=True)
        pytest.fail(
            "Die synthetische MSG-Datei konnte nicht erzeugt werden. "
            "outlook_msg ist als Parser-/Validierungs-Backup installiert, kann aber "
            "in Version 1.0.0 keine neue MSG-Datei schreiben. "
            "Verwende Outlook oder setze MCP_UNIVERSITY_LIVE_MAIL_PATH auf eine vorhandene .msg-Datei."
        )
    assert message_path.is_file(), f"Outlook hat keine MSG-Datei erzeugt: {message_path}"
    print(f"[LIVE] MSG-Datei erstellt: {message_path}", flush=True)
    return message_path


def _live_mail_path(config: object, tmp_path: Path) -> Path:
    """Ermittelt eine echte Outlook-``.msg``-Datei für den Live-Test.

    Args:
        config: Projektkonfiguration mit dem Trainingsdatenpfad.
        tmp_path: Temporärer pytest-Ordner für eine synthetische MSG-Datei.

    Returns:
        Path: Vorhandene oder synthetisch erzeugte Outlook-MSG-Datei.
    """
    configured_mail = os.environ.get("MCP_UNIVERSITY_LIVE_MAIL_PATH")
    if configured_mail:
        mail_path = Path(configured_mail)
        assert mail_path.is_file(), f"Live-Mail fehlt: {mail_path}"
        assert mail_path.suffix.lower() == ".msg", (
            "Das Transformer-Klassifikationsmodell benötigt eine echte Outlook-.msg-Datei."
        )
        try:
            from outlook_msg import Message

            backup_message = Message(str(mail_path))
            assert backup_message.body, f"Die vorhandene MSG-Datei enthält keinen Body: {mail_path}"
            print(
                "[LIVE] outlook_msg-Backupprüfung erfolgreich: "
                f"Betreff={backup_message.subject!r}",
                flush=True,
            )
        except Exception as exc:
            pytest.fail(f"Vorhandene MSG-Datei konnte mit outlook_msg nicht gelesen werden: {exc}")
        print(f"[LIVE] Verwende vorhandene MSG-Datei: {mail_path}", flush=True)
        return mail_path
    print("[LIVE] Keine MSG-Datei angegeben; erzeuge Testmail mit exakt definiertem Inhalt.", flush=True)
    return _create_synthetic_msg(tmp_path)


def test_live_windows_bachelor_thesis_reply_uses_real_pipeline(tmp_path: Path) -> None:
    """Führt Klassifizierung, LLM, Memory, Vektorsuche und Webzugriff real aus.

    Args:
        tmp_path: Temporärer Ordner für die Testmail.

    Returns:
        None
    """
    print("[LIVE] 1/7 Lade Projektkonfiguration ...", flush=True)
    config = get_config()
    assert config.llm.base_url, "Für diesen Test muss ein lokaler Ollama-Endpunkt konfiguriert sein."
    assert not str(config.llm.base_url).startswith(("https://", "http://api.")), (
        "Der Live-Test darf kein Cloud-LLM verwenden; konfiguriere einen lokalen Ollama-Endpunkt."
    )

    mail_path = _live_mail_path(config, tmp_path)

    print("[LIVE] 2/7 Lade Klassifikationsmodell data/email_classifier_transformer.pkl ...", flush=True)
    classifier = EmailClassifier()
    classifier.load(_live_classifier_model())
    print("[LIVE] 3/7 Prüfe Mailinhalt und klassifiziere die Nachricht ...", flush=True)
    parsed_mail = classifier.academic_parser.parse(mail_path)
    for required_phrase in ("Bachelorarbeit", "Kriterien", "Max Mustermann"):
        assert required_phrase.lower() in parsed_mail.lower(), (
            f"Die Live-Mail enthält nicht den erwarteten Inhalt: {required_phrase}"
        )
    classification = classifier.predict(mail_path)
    print(
        f"[LIVE] Klassifizierung: {classification['prediction']} "
        f"(Konfidenz: {classification.get('confidence', 'n/a')})",
        flush=True,
    )
    assert classification["prediction"] == "BachelorThesis", classification

    print("[LIVE] 4/7 Initialisiere Controller und prüfe lokalen Memory-Index ...", flush=True)
    controller = EmailController(use_action_classifier=False)
    trace = ProcessTrace(
        storage_dir=config.data_dir / "process_traces",
        mail_path=mail_path,
        mail_data={
            "email_class": classification["prediction"],
            "subject": "Bewertungskriterien für eine Bachelorarbeit",
            "test": "live_windows_bachelor_thesis_reply",
        },
    )
    controller.set_process_trace(trace)
    print(f"[LIVE] Prozess-Trace: {trace.path}", flush=True)
    assert "BachelorThesis" in controller.memory_paths
    assert "BachelorThesis" in controller.class_to_memory_index
    memory_index = config.data_dir / "memory" / controller.class_to_memory_index["BachelorThesis"]
    assert memory_index.exists(), f"Lokaler Memory-Index fehlt: {memory_index}"

    print("[LIVE] 5/7 Führe echte Internetsuche/Web-Crawling aus ...", flush=True)
    # Erzwingt einen echten Besuch der in web_sources.yaml eingetragenen URL,
    # statt einen eventuell vorhandenen Cache als Erfolg zu akzeptieren.
    web_data = controller.web_crawler_manager.crawl_and_cache("BachelorThesis", force=True)
    assert web_data is not None
    assert web_data["root_url"] == controller.web_crawler_manager.get_url("BachelorThesis")
    assert web_data["pages"] or web_data["pdfs"]

    print("[LIVE] 6/7 Erzeuge Antwort mit lokalem LLM, Memory, OKF und Webkontext ...", flush=True)
    try:
        subject, reply, attach = controller.generate_reply(
            mail_path=mail_path,
            email_class=classification["prediction"],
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

    print(f"[LIVE] Antwort erzeugt. Betreff: {subject}", flush=True)
    print("[LIVE] Antworttext:\n" + reply, flush=True)
    print("[LIVE] 7/7 Prüfe Antwortinhalt ...", flush=True)
    assert attach is False
    assert subject
    assert reply
    assert any(
        criterion.lower() in reply.lower()
        for criterion in (
            "Problemdefinition",
            "fachliche Tiefe",
            "Methodik",
            "wissenschaftliches Arbeiten",
            "Selbstständigkeit",
        )
    )
