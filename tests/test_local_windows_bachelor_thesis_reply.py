"""Lokaler Windows-Test für die Beantwortung einer Bachelorarbeitsanfrage.

Der Test ist absichtlich kein CI-Test: Er dokumentiert den vollständigen lokalen
Retrieval-Pfad für eine konkrete E-Mail und verhindert dabei echte LLM-,
Vektordatenbank- und HTTP-Aufrufe.
"""

import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from email_classifier.controller import EmailController
from mcp_university.crawler.web_crawler import WebCrawlerManager


pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or os.environ.get("MCP_UNIVERSITY_RUN_LOCAL_WINDOWS_TESTS") != "1",
    reason=(
        "Nur lokal unter Windows ausführen: "
        "MCP_UNIVERSITY_RUN_LOCAL_WINDOWS_TESTS=1 setzen."
    ),
)


INCOMING_MAIL = """Sehr geehrter Prof. Dr. Gaida,
können Sie mir bitte mitteilen nach welchen Kriterien Sie eine Bachelorarbeit bewerten?
Mit freundlichen Grüßen,
Max Mustermann"""


def test_local_windows_bachelor_thesis_reply_uses_all_sources(tmp_path: Path) -> None:
    """Prüft Klassifizierung, Memory, Vektorsuche, OKF und Webquelle der Antwort.

    Args:
        tmp_path: Von pytest bereitgestelltes temporäres Testverzeichnis.

    Returns:
        None
    """
    memory_path = tmp_path / "BachelorThesen" / "Memory"
    okf_path = memory_path.parent / "okf"
    memory_path.mkdir(parents=True)
    okf_concepts_path = okf_path / "concepts"
    okf_concepts_path.mkdir(parents=True)

    (okf_path / "index.md").write_text(
        "# OKF\n\n- [Bewertungskriterien](concepts/bewertung.md)\n",
        encoding="utf-8",
    )
    (okf_concepts_path / "bewertung.md").write_text(
        """---
type: Concept
status: stable
stale_after: 2099-12-31
verified: human: Prof. Dr. Gaida
sources:
  - local-university-guidance
---
# Bewertungskriterien
Problemdefinition, fachliche Tiefe, Methodik, technische Umsetzung,
kritische Reflexion, wissenschaftliches Arbeiten, Struktur und Selbstständigkeit.
""",
        encoding="utf-8",
    )

    memory_index_path = tmp_path / "data" / "memory" / "BachelorThesis"
    memory_index_path.mkdir(parents=True)
    config = SimpleNamespace(
        data_dir=tmp_path / "data",
        config_dir=tmp_path / "config",
        llm=SimpleNamespace(model="local-test-model", base_url="http://localhost:11434"),
        user=SimpleNamespace(emails=["prof.gaida@th-koeln.de"]),
    )

    memory_config_path = tmp_path / "classifier_memory_paths.yaml"
    memory_config_path.write_text(
        f'class_paths:\n  BachelorThesis: "{memory_path.as_posix()}"\n',
        encoding="utf-8",
    )
    web_url = "https://dgaida.github.io/student_projects/"
    web_config_path = Path("config/web_sources.yaml")
    assert web_config_path.exists(), "Die projektweite config/web_sources.yaml fehlt."

    llm = MagicMock()
    llm.client.chat.return_value = {
        "message": {
            "content": (
                "Problemdefinition und Zielsetzung\n"
                "Fachliche Tiefe und Informatikbezug\n"
                "Methodik und Vorgehen"
            )
        }
    }
    agent = MagicMock()
    agent.chat.side_effect = [
        "NO_APPOINTMENT_RELEVANCE",
        """ANHANG: NEIN
BETREFF: Bewertungskriterien für Bachelorarbeiten
TEXT:
Guten Tag Herr Mustermann,

gerne erläutere ich Ihnen die Kriterien. Bewertet werden insbesondere Problemdefinition und Zielsetzung, fachliche Tiefe und Informatikbezug, Methodik und Vorgehen, technische Umsetzung und Ergebnisse, kritische Reflexion, wissenschaftliches Arbeiten und Literatur, Struktur und Verständlichkeit sowie Selbstständigkeit und Originalität.

Mit freundlichen Grüßen
Prof. Dr. Daniel Gaida""",
    ]

    vector_search = MagicMock(
        return_value=[
            {
                "content": "Eine Bachelorarbeit wird anhand von Zielsetzung, Methodik und Ergebnissen bewertet.",
                "score": 0.95,
            }
        ]
    )
    fake_index = MagicMock(search=vector_search)

    web_manager = WebCrawlerManager(
        config_path=str(web_config_path),
        cache_base_dir=tmp_path / "web-cache",
    )
    assert web_manager.get_url("BachelorThesis") == web_url
    web_manager._crawl_url_crawl4ai = MagicMock(
        side_effect=RuntimeError("Lokaler Test verwendet den HTTP-Fallback.")
    )
    web_manager._crawl_url_fallback = MagicMock(
        return_value=(
            "Offizielle Hinweise: Problemdefinition, Methodik, Ergebnisse, "
            "Reflexion und wissenschaftliche Qualität sind relevante Kriterien."
        )
    )
    web_response = MagicMock(status_code=200, encoding="utf-8", text="<html><body>Keine Unterseiten</body></html>")
    bm25 = MagicMock()
    bm25.return_value.get_scores.return_value = [1.0]

    mail_path = tmp_path / "max_mustermann.msg"
    mail_path.write_bytes(b"lokale Testmail")

    with (
        patch("email_classifier.controller.get_config", return_value=config),
        patch("email_classifier.controller.Summarizer", return_value=llm),
        patch("email_classifier.controller.PersonProfiler"),
        patch("email_classifier.controller.Agent", return_value=agent),
        patch("email_classifier.controller.MEMORY_CONFIG_PATH", memory_config_path),
        patch("email_classifier.controller.SearchIndex", return_value=fake_index),
        patch("email_classifier.controller.BM25Okapi", bm25),
        patch("mcp_university.crawler.web_crawler.requests.get", return_value=web_response),
    ):
        controller = EmailController(use_action_classifier=False)
        controller.web_crawler_manager = web_manager
        controller.mail_parser.parse = MagicMock(return_value=INCOMING_MAIL)
        controller.mail_parser.extract_latest_message = MagicMock(return_value=INCOMING_MAIL)

        classifier = MagicMock()
        classifier.predict.return_value = {"prediction": "BachelorThesis", "confidence": 0.99}
        classification = classifier.predict(mail_path)
        assert classification["prediction"] == "BachelorThesis"

        subject, reply, attach = controller.generate_reply(
            mail_path=mail_path,
            email_class=classification["prediction"],
            action_idx=0,
            sender_name="Max Mustermann",
            sender_email="max.mustermann@example.org",
            honorific="Sie",
        )

    assert subject == "Bewertungskriterien für Bachelorarbeiten"
    assert attach is False
    for criterion in (
        "Problemdefinition",
        "fachliche Tiefe",
        "Methodik",
        "technische Umsetzung",
        "kritische Reflexion",
        "wissenschaftliches Arbeiten",
        "Selbstständigkeit",
    ):
        assert criterion in reply

    assert vector_search.called, "Die lokale Vektordatenbank wurde nicht angefragt."
    final_prompt = agent.chat.call_args_list[-1].kwargs["messages"][0]["content"]
    assert "Bewertungskriterien" in final_prompt
    assert "Eine Bachelorarbeit wird anhand" in final_prompt
    assert "STRUKTURIERTES WISSEN AUS OKF" in final_prompt
    assert web_url in final_prompt
    web_manager._crawl_url_fallback.assert_called_once_with(web_url)
    assert controller._resolve_okf_path("BachelorThesis") == okf_path
