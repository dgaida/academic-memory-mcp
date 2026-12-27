"""Tests for test_controller_logic_extended.py."""
import pytest
import yaml
from unittest.mock import MagicMock, patch
from pathlib import Path
from email_classifier.controller import EmailController
from datetime import datetime

@pytest.fixture
def mock_controller_deps(tmp_path):
    """Test function docstring."""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    
    # Paths for config files
    config_path = config_dir / "folders.yaml"
    memory_config_path = config_dir / "classifier_memory_paths.yaml"

    class_paths = {"Exam": str(tmp_path / "exams")}
    with open(config_path, "w") as f:
        yaml.dump({"class_paths": class_paths}, f)
        
    memory_paths = {"Exam": "exam_memory"}
    with open(memory_config_path, "w") as f:
        yaml.dump({"class_paths": memory_paths}, f)
    
    # Patch the controller to use this path
    with patch("email_classifier.controller.MEMORY_CONFIG_PATH", memory_config_path):
        with patch('email_classifier.controller.get_config') as mock_get_config:
            mock_cfg = MagicMock()
            mock_cfg.config_dir = config_dir
            mock_cfg.data_dir = tmp_path / "data"
            mock_cfg.data_dir.mkdir()
            mock_cfg.embeddings.model = "test-emb-model"
            mock_cfg.user.emails = ["prof@th-koeln.de"]
            mock_get_config.return_value = mock_cfg

            with patch('email_classifier.controller.MCPAgent'),                  patch('email_classifier.controller.Agent'),                  patch('email_classifier.controller.Summarizer'):
                controller = EmailController(config_path=str(config_path))
                # Manually inject memory index
                controller.class_to_memory_index = {"Exam": "exam_memory"}
                yield controller, mock_cfg

def test_get_memory_context_not_configured(mock_controller_deps):
    """Test function docstring."""
    controller, _ = mock_controller_deps
    res = controller._get_memory_context("content", "UnknownClass")
    assert res == ""

def test_get_memory_context_success(mock_controller_deps, tmp_path):
    """Test function docstring."""
    controller, cfg = mock_controller_deps
    
    # Setup memory index dir
    index_dir = cfg.data_dir / "memory" / "exam_memory"
    index_dir.mkdir(parents=True)
    
    mock_summarizer = controller.summarizer
    mock_summarizer.client.chat.return_value = {
        "message": {"content": "Question 1\nQuestion 2\nQuestion 3"}
    }
    
    with patch('email_classifier.controller.SearchIndex') as mock_index_cls:
        mock_index = mock_index_cls.return_value
        mock_index.search.return_value = [{"content": "Relevant answer", "score": 0.9}]
        
        res = controller._get_memory_context("I have a question about the exam.", "Exam")
        
        assert "RELEVANTE INFORMATIONEN" in res
        assert "Relevant answer" in res


def test_memory_context_logs_index_and_results(mock_controller_deps, caplog):
    """Testet transparente Logs für Pfad, Trefferzahl, Score und Quelle."""
    controller, cfg = mock_controller_deps
    index_dir = cfg.data_dir / "memory" / "exam_memory"
    index_dir.mkdir(parents=True)

    with patch('email_classifier.controller.SearchIndex') as mock_index_cls:
        mock_index_cls.return_value.search.return_value = [
            {
                "path": "D:/knowledge/exam.md",
                "content": "Relevante Prüfungsinformation",
                "score": 0.875,
            }
        ]
        with caplog.at_level("INFO"):
            context = controller._get_memory_context(
                "Prüfungsfrage",
                "Exam",
                queries=["Welche Prüfungsregel gilt?"],
            )

    assert "Relevante Prüfungsinformation" in context
    assert f"Pfad={index_dir}" in caplog.text
    assert "Score=0.8750" in caplog.text
    assert "Quelle=D:/knowledge/exam.md" in caplog.text


def test_memory_trace_contains_queries_and_zero_hit_reports(mock_controller_deps):
    """Speichert auch erfolglose Suchanfragen strukturiert im Prozess-Trace."""
    controller, cfg = mock_controller_deps
    index_dir = cfg.data_dir / "memory" / "exam_memory"
    index_dir.mkdir(parents=True)
    controller.process_trace = MagicMock()

    with patch("email_classifier.controller.SearchIndex") as mock_index_cls:
        mock_index_cls.return_value.search.return_value = []
        context = controller._get_memory_context(
            "Prüfungsfrage",
            "Exam",
            queries=["Welche Dokumente sind erforderlich?"],
        )

    assert context == ""
    completed_calls = [
        call
        for call in controller.process_trace.node.call_args_list
        if call.args[0] == "memory" and call.args[2] == "completed"
    ]
    report = completed_calls[-1].args[3]
    assert report["queries"] == ["Welche Dokumente sind erforderlich?"]
    assert report["searches"][0]["hit_count"] == 0
    assert report["searches"][0]["hits"] == []
    assert report["selected_chunks"] == []

def test_get_memory_context_exception(mock_controller_deps, tmp_path):
    """Test function docstring."""
    controller, cfg = mock_controller_deps
    index_dir = cfg.data_dir / "memory" / "exam_memory"
    index_dir.mkdir(parents=True)
    
    controller.summarizer.client.chat.side_effect = Exception("LLM fail")
    res = controller._get_memory_context("content", "Exam")
    assert res == ""


def test_get_okf_context_uses_relevant_pav_artifact(mock_controller_deps, tmp_path):
    """Testet Retrieval aus einem PAV-OKF für Erst- und Zweitprüfer."""
    controller, _ = mock_controller_deps
    memory_path = tmp_path / "PAV" / "Memory"
    okf_path = tmp_path / "PAV" / "okf"
    definitions_path = okf_path / "definitions"
    memory_path.mkdir(parents=True)
    definitions_path.mkdir(parents=True)
    (okf_path / "index.md").write_text('---\nokf_version: "0.2"\n---\n', encoding="utf-8")
    (definitions_path / "pruefer.md").write_text(
        "Der Erstprüfer betreut und bewertet die Arbeit. Der Zweitprüfer erstellt eine unabhängige zweite Bewertung.",
        encoding="utf-8",
    )
    controller.memory_paths["PAV_Divers"] = str(memory_path)

    context = controller._get_okf_context(
        "Was ist der Unterschied zwischen Erst- und Zweitprüfer?",
        "PAV_Divers",
    )

    assert "STRUKTURIERTES WISSEN AUS OKF" in context
    assert "Erstprüfer" in context
    assert "Zweitprüfer" in context


def test_get_okf_context_prefers_structured_artifacts_over_documents(
    mock_controller_deps,
    tmp_path,
    caplog,
):
    """Testet Progressive Disclosure und den Dokument-Fallback des OKF-Retrievals."""
    controller, _ = mock_controller_deps
    okf_path = tmp_path / "PAV" / "okf"
    concepts_path = okf_path / "concepts"
    documents_path = okf_path / "documents"
    concepts_path.mkdir(parents=True)
    documents_path.mkdir(parents=True)
    (okf_path / "index.md").write_text(
        "---\nokf_version: '0.2'\n---\n"
        "## Concepts\n- [Prüferrolle](concepts/prueferrolle.md) - CaMS Prüferrolle\n"
        "## Documents\n- [CaMS-Handbuch](documents/cams.md)\n",
        encoding="utf-8",
    )
    (concepts_path / "prueferrolle.md").write_text(
        "---\ntype: Concept\ntitle: Prüferrolle\n"
        "sources:\n- id: cams\n  resource: /documents/cams.md\n---\n"
        "# Prüferrolle\nDie Prüferrolle erlaubt die Bearbeitung zugewiesener Prüfungen in CaMS.",
        encoding="utf-8",
    )
    (documents_path / "cams.md").write_text(
        "---\ntype: Reference\ntitle: CaMS-Handbuch\n---\n"
        "CaMS Prüferrolle " * 100,
        encoding="utf-8",
    )
    controller.memory_paths["PAV_Prüfungsplanung"] = str(okf_path)

    with caplog.at_level("INFO"):
        context = controller._get_okf_context(
            "Meine Prüferrolle ist in CaMS nicht sichtbar.",
            "PAV_Prüfungsplanung",
            queries=["Wie wird die Prüferrolle in CaMS sichtbar?"],
        )

    assert "concepts/prueferrolle.md" in context
    assert "documents/cams.md`" not in context
    assert "documents nur als Fallback" in caplog.text
    assert "Typ=Concept" in caplog.text
    assert "Provenienz=vorhanden" in caplog.text


def test_generate_reply_combines_okf_memory_and_web_sources(mock_controller_deps, tmp_path):
    """Testet, dass die finale Antwort alle drei Wissensquellen erhält."""
    controller, _ = mock_controller_deps
    mail_path = tmp_path / "question.msg"
    mail_path.write_text("mail", encoding="utf-8")
    controller.agent.chat.side_effect = [
        "NO_APPOINTMENT_RELEVANCE",
        "ANHANG: NEIN\nBETREFF: Prüfende\nTEXT:\nDer Erstprüfer betreut, der Zweitprüfer bewertet unabhängig.",
    ]
    controller.summarizer.client.chat.return_value = {
        "message": {"content": "Was gilt für Erstprüfer?\nWas gilt für Zweitprüfer?"}
    }
    with patch.object(controller.mail_parser, "parse", return_value="Was ist der Unterschied zwischen Erst- und Zweitprüfer?"), \
         patch.object(controller.mail_parser, "extract_latest_message", side_effect=lambda content: content), \
         patch.object(controller, "_get_okf_context", return_value="OKF-PAV") as mock_okf_context, \
         patch.object(controller, "_get_memory_context", return_value="MEMORY-VEKTOR") as mock_memory_context, \
         patch.object(controller.web_crawler_manager, "is_configured", return_value=True), \
         patch.object(controller.web_crawler_manager, "get_relevant_context", return_value="WEB-HOCHSCHULGESETZ") as mock_web_context:
        subject, reply, _ = controller.generate_reply(
            mail_path,
            action_idx=0,
            email_class="PAV_Divers",
        )

    final_prompt = controller.agent.chat.call_args_list[-1].kwargs["messages"][0]["content"]
    assert "OKF-PAV" in final_prompt
    assert "MEMORY-VEKTOR" in final_prompt
    assert "WEB-HOCHSCHULGESETZ" in final_prompt
    assert "amtliche Web-Quelle vor OKF-Artefakt vor ursprünglichem Memory-Chunk" in final_prompt
    assert "Der fertige E-Mail-Text darf weder Wissensquellen" in final_prompt
    assert "Dazu liegen mir derzeit keine verlässlichen Informationen vor." in final_prompt
    assert "Schreibe niemals, dass Angaben in Wissensquellen" in final_prompt
    assert subject == "Prüfende"
    assert "unabhängig" in reply
    mock_okf_context.assert_called_once_with(
        "Was ist der Unterschied zwischen Erst- und Zweitprüfer?",
        "PAV_Divers",
        queries=["Was gilt für Erstprüfer?", "Was gilt für Zweitprüfer?"],
    )
    mock_memory_context.assert_called_once_with(
        "Was ist der Unterschied zwischen Erst- und Zweitprüfer?",
        "PAV_Divers",
        queries=["Was gilt für Erstprüfer?", "Was gilt für Zweitprüfer?"],
    )
    mock_web_context.assert_called_once_with(
        "PAV_Divers",
        "Was ist der Unterschied zwischen Erst- und Zweitprüfer?",
        queries=["Was gilt für Erstprüfer?", "Was gilt für Zweitprüfer?"],
    )


def test_generate_reply_rewrites_internal_source_disclosure(
    mock_controller_deps, tmp_path
):
    """Entfernt interne Wissenshinweise aus einem erzeugten E-Mail-Text.

    Args:
        mock_controller_deps: Gemockter Controller samt Abhängigkeiten.
        tmp_path: Temporäres Verzeichnis für die Testmail.

    Returns:
        None
    """
    controller, _ = mock_controller_deps
    mail_path = tmp_path / "question.msg"
    mail_path.write_text("mail", encoding="utf-8")
    controller.agent.chat.side_effect = [
        "NO_APPOINTMENT_RELEVANCE",
        (
            "ANHANG: NEIN\nBETREFF: Prüfungsmodalitäten\nTEXT:\n"
            "Die Prozedur ist in den aktuellen Wissensquellen nicht hinterlegt."
        ),
        "Dazu kann ich Ihnen derzeit leider keine verlässliche Auskunft geben.",
    ]
    with patch.object(
        controller.mail_parser,
        "parse",
        return_value="Wie ändere ich die Prüfungsmodalitäten?",
    ), patch.object(
        controller.mail_parser,
        "extract_latest_message",
        side_effect=lambda content: content,
    ):
        subject, reply, _ = controller.generate_reply(mail_path, action_idx=0)

    assert subject == "Prüfungsmodalitäten"
    assert reply == "Dazu kann ich Ihnen derzeit leider keine verlässliche Auskunft geben."
    assert "Wissensquellen" not in reply
    rewrite_prompt = controller.agent.chat.call_args_list[-1].kwargs["messages"][0][
        "content"
    ]
    assert "Entferne ausnahmslos jeden Hinweis auf" in rewrite_prompt

def test_get_similarity_info_error_path(mock_controller_deps, tmp_path):
    """Test function docstring."""
    controller, _ = mock_controller_deps
    
    # Create a dummy email file
    email_file = tmp_path / "email.msg"
    email_file.write_text("dummy")
    
    # Create another email file for the same student
    student_dir = tmp_path / "exams" / "2024_WS" / "Mustermann"
    student_dir.mkdir(parents=True)
    other_mail = student_dir / "other.msg"
    other_mail.write_text("other")

    # This will trigger the exception in get_similarity_info
    with patch('email_classifier.controller.get_model', return_value=None):
        with patch.object(controller.mail_parser, 'get_email_details', side_effect=[
            {"subject": "Subject"},
            {"subject": "Other Subject"}
        ]):
            with patch.object(controller.mail_parser, 'get_email_date', return_value=datetime.now()):
                res = controller.get_similarity_info(email_file, "Mustermann")
                assert "Fehler bei Similarity-Suche" in res

def test_classify_action_success(mock_controller_deps, tmp_path):
    """Test function docstring."""
    controller, _ = mock_controller_deps
    mail_path = tmp_path / "action.msg"
    mail_path.write_text("Hello")
    
    with patch.object(controller.mail_parser, 'parse', return_value="Hello"),          patch.object(controller.mail_parser, 'extract_latest_message', return_value="Hello"),          patch.object(controller.agent, 'chat', return_value="3"):
        
        # 3 is option 3 (index 2)
        idx = controller.classify_action(mail_path, "Context")
        assert idx == 2

def test_classify_action_fallback(mock_controller_deps, tmp_path):
    """Test function docstring."""
    controller, _ = mock_controller_deps
    mail_path = tmp_path / "action.msg"
    mail_path.write_text("Hello")
    
    with patch.object(controller.agent, 'chat', side_effect=Exception("Agent error")):
        idx = controller.classify_action(mail_path, "Context")
        assert idx == 0

def test_execute_action_archive(mock_controller_deps, tmp_path):
    """Test function docstring."""
    controller, _ = mock_controller_deps
    res = controller.execute_action(1, tmp_path / "mail.msg", {})
    assert "archiviert" in res

def test_execute_action_reply(mock_controller_deps, tmp_path):
    """Test function docstring."""
    controller, _ = mock_controller_deps
    # 0 = olMailItem reply
    with patch.object(controller, 'generate_reply', return_value=("Subject", "Draft", False)):
        with patch('email_classifier.controller.create_outlook_draft', return_value=True):
            res = controller.execute_action(0, tmp_path / "mail.msg", {"lastname": "Mustermann"})
            assert "Outlook Entwurf erstellt" in res

def test_execute_mail_skill_labor_access(mock_controller_deps, tmp_path):
    """Testet die Skill-Ausführung für Labor-Schließberechtigungen.

    Args:
        mock_controller_deps: Fixture mit gemockten Controller-Abhängigkeiten.
        tmp_path: Pytest Fixture für ein temporäres Verzeichnis.

    Returns:
        None
    """
    controller, _ = mock_controller_deps
    mail_path = tmp_path / "mail.msg"
    mail_path.write_text("content", encoding="utf-8")
    skill_response = (
        "TO: mitarbeiter@th-koeln.de\n"
        "CC: max.mustermann@smail.th-koeln.de\n"
        "BETREFF: Schließberechtigung Raum 1.242\n"
        "TEXT:\n"
        "Guten Tag Herr X,\n\n"
        "bitte geben Sie Max Mustermann auch eine Schließberechtigung für den Raum 1.242 "
        "(Transponder 66). Danke!\n\n"
        "Viele Grüße,"
    )
    details = {
        "from_email": "max.mustermann@smail.th-koeln.de",
        "from_name": "Max Mustermann",
        "to": [],
        "cc": [],
        "subject": "Schließberechtigung",
    }

    with patch.object(
        controller.mail_parser,
        "parse",
        return_value="Bitte Schließberechtigung für Max Mustermann.",
    ), patch.object(
        controller.mail_parser,
        "extract_latest_message",
        return_value="Bitte Schließberechtigung für Max Mustermann.",
    ), patch.object(
        controller.mail_parser,
        "get_email_details",
        return_value=details,
    ), patch.object(
        controller.agent,
        "chat",
        return_value=skill_response,
    ), patch("email_classifier.controller.create_outlook_draft", return_value=True) as mock_draft:
        result = controller.execute_mail_skill(
            "Labor-Schließberechtigung",
            mail_path,
            {"lastname": "Mustermann"},
        )

    assert "Outlook Entwurf per Skill erstellt" in result
    mock_draft.assert_called_once()
    call_kwargs = mock_draft.call_args.kwargs
    assert call_kwargs["recipient"] == "mitarbeiter@th-koeln.de"
    assert call_kwargs["cc"] == ["max.mustermann@smail.th-koeln.de"]


def test_generate_reply_archive(mock_controller_deps, tmp_path):
    """Test function docstring."""
    controller, _ = mock_controller_deps
    mail_path = tmp_path / "mail.msg"
    mail_path.write_text("content")
    
    # 1 = archive
    res = controller.generate_reply(mail_path, "summary", Path("skill"), "doc", Path("persona"), "ctx", Path("apt"), "Sender", "student@test.de", action_idx=1)
    assert res == ("NO_REPLY_NEEDED", "Archivieren", False)

def test_run_sort_no_model(mock_controller_deps, tmp_path):
    """Test function docstring."""
    controller, _ = mock_controller_deps
    with patch('email_classifier.controller.resolve_model_path', return_value=Path("nonexistent.pkl")):
        with pytest.raises(FileNotFoundError):
            controller.run_sort(str(tmp_path))

def test_parse_report_simple(mock_controller_deps, tmp_path):
    """Test function docstring."""
    controller, _ = mock_controller_deps
    report = tmp_path / "sorted_emails.md"
    report.write_text("# Sortierte E-Mails\n\n## ClassA\n| Semester | Nachname | Ordner | Datei |\n| --- | --- | --- | --- |\n| 2024_WS | Name | Inbox | path/to/mail.msg |\n")
    
    emails = controller.parse_report(report)
    assert len(emails) == 1
    assert emails[0]["class"] == "ClassA"
    assert emails[0]["lastname"] == "Name"
