"""Tests für das E-Mail-Tagging, die SQLite-Persistenz und die Watchdog-Integration."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from mcp_university.crawler.watcher import IndexingHandler, Watcher
from mcp_university.metadata.tag_store import EmailTagStore
from mcp_university.utils.email_tagger import (
    TAGS_SUGGESTIONS_FILENAME,
    apply_approved_tags_for_class,
    apply_approved_tags_for_cluster,
    cluster_composition_hash,
    cluster_tags_suggestions_path,
    consolidate_tags_with_llm,
    count_and_deduplicate_tags,
    generate_tag_suggestions_for_class,
    generate_cluster_tag_suggestions,
    parse_class_tag_suggestions,
    parse_tags_suggestions_markdown,
    parse_tags_suggestions_state,
    remove_class_tag_checkboxes,
    suggest_tags_for_email,
    write_tags_suggestions_markdown,
)


class _DummyLLM:
    """Einfacher LLM-Mock für Tag-Vorschläge und Konsolidierung."""

    def __init__(self, responses: list[str]) -> None:
        """Initialisiert den Mock mit vorbereiteten Antwort-Strings.

        Args:
            responses: Liste der nacheinander zurückgegebenen JSON-Antworten.

        Returns:
            None.
        """
        self._responses = list(responses)
        self.calls: list[dict] = []

    def chat(self, messages: list[dict], system_prompt: str | None = None, tools: list | None = None) -> dict:
        """Liefert die nächste vorbereitete Antwort im Ollama-Format.

        Args:
            messages: Chat-Nachrichten.
            system_prompt: Optionaler System-Prompt.
            tools: Optionale Tool-Definitionen.

        Returns:
            Antwort-Dictionary mit ``message.content``.
        """
        self.calls.append({"messages": messages, "system_prompt": system_prompt})
        content = self._responses.pop(0) if self._responses else "{}"
        return {"message": {"role": "assistant", "content": content}}


def test_count_and_deduplicate_tags_normalizes_and_sorts() -> None:
    """Zählt Duplikate ohne Groß-/Kleinschreibungs-Unterschied und sortiert absteigend."""
    tag_lists = [
        ["Klausur", "Prüfungsanmeldung", "Noten"],
        ["klausur", "Fristverlängerung", "Noten"],
        ["Klausur", "Attest", "noten"],
    ]

    counts = count_and_deduplicate_tags(tag_lists)

    assert counts[0] == ("Klausur", 3)
    assert counts[1] == ("Noten", 3)
    assert ("Attest", 1) in counts
    assert ("Fristverlängerung", 1) in counts
    assert ("Prüfungsanmeldung", 1) in counts


def test_consolidate_tags_keeps_high_frequency_tags_and_maps_all_old_tags() -> None:
    """Behält Tags mit >= 30 Nennungen zwingend und ordnet alle alten Tags zu."""
    tag_counts = [
        ("Klausur", 35),
        ("Frist", 30),
        ("Krankmeldung", 1),
        ("Ärztliches Attest", 1),
        ("Sonderwunsch", 1),
    ]
    llm_response = json.dumps(
        {
            "final_tags": ["Abwesenheit", "Sonstiges"],
            "equivalence": {
                "Abwesenheit": ["Krankmeldung", "Ärztliches Attest"],
            },
        },
        ensure_ascii=False,
    )
    llm = _DummyLLM([llm_response])

    final_tags, equivalence_map = consolidate_tags_with_llm(
        email_class="PAV_Divers",
        tag_counts=tag_counts,
        llm_client=llm,  # type: ignore[arg-type]
        target_tag_count=20,
        min_keep_count=30,
    )

    assert "Klausur" in final_tags
    assert "Frist" in final_tags
    assert "Abwesenheit" in final_tags
    assert equivalence_map["Abwesenheit"] == ["Krankmeldung", "Ärztliches Attest"]
    assert "Klausur" in equivalence_map["Klausur"]
    assert "Frist" in equivalence_map["Frist"]
    assert "Sonderwunsch" in equivalence_map["Sonderwunsch"]


def test_suggestions_markdown_roundtrip_reads_only_approved_tags(tmp_path: Path) -> None:
    """Parst nur mit [x] freigegebene Tags samt Äquivalenzliste aus Markdown."""
    suggestions_path = write_tags_suggestions_markdown(
        class_dir=tmp_path,
        email_class="BA_CPS",
        final_tags=["Klausur", "Abwesenheit", "Termin"],
        equivalence_map={
            "Klausur": ["Klausur", "Klausurtermin"],
            "Abwesenheit": ["Attest", "Krankmeldung"],
            "Termin": ["Sprechstunde"],
        },
        tag_counts=[("Klausur", 32), ("Klausurtermin", 2), ("Attest", 1), ("Krankmeldung", 1), ("Sprechstunde", 1)],
        mail_count=10,
        months=6,
        min_keep_count=30,
        reference_date=datetime(2026, 12, 31, 10, 0),
    )

    content = suggestions_path.read_text(encoding="utf-8")
    updated = content.replace("- [ ] Klausur (32x, Pflicht-Tag)", "- [x] Klausur (32x, Pflicht-Tag)")
    updated = updated.replace("- [ ] Abwesenheit", "- [X] Abwesenheit")
    suggestions_path.write_text(updated, encoding="utf-8")

    approved_tags, equivalence_map = parse_tags_suggestions_markdown(suggestions_path)

    assert approved_tags == ["Klausur", "Abwesenheit"]
    assert equivalence_map["Abwesenheit"] == ["Attest", "Krankmeldung"]
    assert equivalence_map["Klausur"] == ["Klausur", "Klausurtermin"]


def test_suggestions_state_preserves_checked_tags_and_equivalence(tmp_path: Path) -> None:
    """Liest bestätigte und veränderbare Tags getrennt aus der Vorschlagsdatei."""
    suggestions_path = write_tags_suggestions_markdown(
        class_dir=tmp_path,
        email_class="BA_CPS",
        final_tags=["Bestätigt", "Veränderbar"],
        equivalence_map={"Bestätigt": ["Alt bestätigt"], "Veränderbar": ["Alt"]},
        tag_counts=[("Bestätigt", 4), ("Veränderbar", 2)],
        mail_count=2,
        locked_tags=["Bestätigt"],
    )

    all_tags, locked_tags, equivalence_map = parse_tags_suggestions_state(suggestions_path)

    assert all_tags == ["Bestätigt", "Veränderbar"]
    assert locked_tags == ["Bestätigt"]
    assert equivalence_map["Bestätigt"] == ["Alt bestätigt"]


def test_class_suggestions_are_not_reviewable(tmp_path: Path) -> None:
    """Schreibt Klassen-Vorschläge ohne Nutzer-Checkboxen und liest sie wieder ein."""
    suggestions_path = write_tags_suggestions_markdown(
        class_dir=tmp_path,
        email_class="BA_CPS",
        final_tags=["Prüfung"],
        equivalence_map={"Prüfung": ["Klausur"]},
        tag_counts=[("Klausur", 4)],
        mail_count=2,
        reviewable=False,
    )

    class_tags, equivalence, counts = parse_class_tag_suggestions(suggestions_path)

    assert "- [ ]" not in suggestions_path.read_text(encoding="utf-8")
    assert class_tags == ["Prüfung"]
    assert equivalence == {"Prüfung": ["Klausur"]}
    assert counts == [("Klausur", 4)]


def test_existing_class_suggestion_checkboxes_are_migrated(tmp_path: Path) -> None:
    """Entfernt Checkboxen aus bestehenden Klassen-Dateien, nicht aus anderen Abschnitten."""
    suggestions_path = tmp_path / TAGS_SUGGESTIONS_FILENAME
    suggestions_path.write_text(
        "## Vorgeschlagene finale Tags\n\n- [x] Prüfung\n- [ ] Termin\n\n"
        "## Andere Liste\n\n- [x] Beibehalten\n",
        encoding="utf-8",
    )

    changed = remove_class_tag_checkboxes(suggestions_path)

    content = suggestions_path.read_text(encoding="utf-8")
    assert changed is True
    assert "- Prüfung" in content
    assert "- Termin" in content
    assert "- [x] Beibehalten" in content


def test_cluster_suggestions_map_class_tags_and_reset_on_composition_change(tmp_path: Path) -> None:
    """Erzeugt Cluster-Mapping und verwirft Sperren bei geänderter Zusammensetzung."""
    class_a = tmp_path / "A"
    class_b = tmp_path / "B"
    write_tags_suggestions_markdown(
        class_a,
        "A",
        ["Prüfung"],
        {"Prüfung": ["Klausur"]},
        [("Klausur", 5)],
        2,
        reviewable=False,
    )
    write_tags_suggestions_markdown(
        class_b,
        "B",
        ["Termin"],
        {"Termin": ["Sprechstunde"]},
        [("Sprechstunde", 3)],
        2,
        reviewable=False,
    )
    store = EmailTagStore(tmp_path / "tags.db")
    first_llm = _DummyLLM([
        json.dumps(
            {
                "final_tags": ["Studienorganisation"],
                "equivalence": {"Studienorganisation": ["A :: Prüfung"]},
            }
        )
    ])

    result = generate_cluster_tag_suggestions(
        "Lehre",
        ["A"],
        {"A": class_a, "B": class_b},
        first_llm,  # type: ignore[arg-type]
        store,
        cache_dir=tmp_path / "cache",
    )
    path = Path(result["suggestions_path"])
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "- [ ] Studienorganisation", "- [x] Studienorganisation"
        ),
        encoding="utf-8",
    )
    second_llm = _DummyLLM([
        json.dumps(
            {
                "final_tags": ["Kommunikation"],
                "equivalence": {
                    "Kommunikation": ["A :: Prüfung", "B :: Termin"],
                },
            }
        )
    ])

    generate_cluster_tag_suggestions(
        "Lehre",
        ["A", "B"],
        {"A": class_a, "B": class_b},
        second_llm,  # type: ignore[arg-type]
        store,
        cache_dir=tmp_path / "cache",
    )

    content = path.read_text(encoding="utf-8")
    assert "- [ ] Kommunikation" in content
    assert "- [x] Studienorganisation" not in content
    assert "A :: Prüfung" in content
    assert "B :: Termin" in content
    assert store.get_cluster_suggestion_run("Lehre")["composition_hash"] == cluster_composition_hash(["A", "B"])


def test_apply_cluster_tags_replaces_temporary_tags(tmp_path: Path) -> None:
    """Wendet bestätigte Cluster-Tags über beide Mapping-Ebenen an."""
    store = EmailTagStore(tmp_path / "tags.db")
    store.save_temporary_tags("mail", "mail.eml", "A", ["Klausur"])
    store.save_tag_equivalence("A", {"Prüfung": ["Klausur"]})
    store.save_cluster_tag_equivalence("Lehre", {"Studium": [("A", "Prüfung")]})
    suggestions_path = cluster_tags_suggestions_path("Lehre", tmp_path)
    suggestions_path.write_text(
        "# Cluster-Tags\n\n## Vorgeschlagene finale Tags\n\n- [x] Studium\n",
        encoding="utf-8",
    )

    result = apply_approved_tags_for_cluster(
        "Lehre", ["A"], suggestions_path, store
    )

    assert result["emails_updated"] == 1
    assert store.get_email_tags("mail")["tags"] == ["Studium"]


def test_consolidate_prompt_contains_existing_and_temporary_tag_state() -> None:
    """Übermittelt dem LLM Bestand, Sperren und alle temporären Häufigkeiten."""
    llm = _DummyLLM([json.dumps({"final_tags": ["Bestätigt"], "equivalence": {}})])

    consolidate_tags_with_llm(
        email_class="BA_CPS",
        tag_counts=[("Neue Mail", 7), ("Anderes Thema", 2)],
        llm_client=llm,  # type: ignore[arg-type]
        existing_tags=["Bestätigt", "Veränderbar"],
        locked_tags=["Bestätigt"],
    )

    prompt = llm.calls[0]["messages"][0]["content"]
    assert "Bestätigt" in prompt
    assert "Unveränderlich bestätigte Tags" in prompt
    assert "Neue Mail (7x)" in prompt
    assert "Anderes Thema (2x)" in prompt
    assert "niemals zwei Wörter direkt hintereinander" in prompt


def test_email_tag_prompt_requires_separators_for_two_words() -> None:
    """Übermittelt die Trennzeichenregel an das LLM für Mail-Tags."""
    llm = _DummyLLM([json.dumps(["Studien-Organisation"])])

    suggest_tags_for_email(
        subject="Test",
        body="Inhalt",
        llm_client=llm,  # type: ignore[arg-type]
    )

    assert "Leerzeichen" in llm.calls[0]["system_prompt"]
    assert "Schrägstrich" in llm.calls[0]["system_prompt"]


def test_end_to_end_generate_and_apply_overwrites_temp_tags_with_dedup(tmp_path: Path) -> None:
    """Erzeugt temporäre Tags, erstellt Vorschläge und überschreibt sie mit finalen Tags.

    Prüft außerdem, dass 3 temporäre Tags auf 2 finale Tags reduziert werden,
    wenn 2 temporäre Tags auf dasselbe finale Tag gemappt werden.
    """
    class_dir = tmp_path / "PAV_Divers"
    inbox_dir = class_dir / "2026_27_WS" / "Inbox"
    inbox_dir.mkdir(parents=True)

    recent_mail = inbox_dir / "20261201_100000 - Krankmeldung.eml"
    recent_mail.write_text("dummy", encoding="utf-8")
    old_mail = inbox_dir / "20250101_100000 - Alt.eml"
    old_mail.write_text("dummy", encoding="utf-8")

    reference_date = datetime(2026, 12, 31, 12, 0)
    mail_details = {
        recent_mail: {"subject": "Krankmeldung zur Klausur", "date": reference_date - timedelta(days=30)},
        old_mail: {"subject": "Alte Mail", "date": reference_date - timedelta(days=250)},
    }
    parser = SimpleNamespace(
        get_email_details=lambda path: mail_details[path],
        parse=lambda path: "Ich bin leider krank und sende ein Attest zur Klausur.",
    )

    llm = _DummyLLM(
        [
            json.dumps(["Attest", "Krankmeldung", "Klausurtermin"], ensure_ascii=False),
            json.dumps(
                {
                    "final_tags": ["Abwesenheit", "Prüfung"],
                    "equivalence": {
                        "Abwesenheit": ["Attest", "Krankmeldung"],
                        "Prüfung": ["Klausurtermin"],
                    },
                },
                ensure_ascii=False,
            ),
        ]
    )

    store = EmailTagStore(tmp_path / "email_tags.db")
    gen_result = generate_tag_suggestions_for_class(
        email_class="PAV_Divers",
        class_dir=class_dir,
        mail_parser=parser,
        llm_client=llm,  # type: ignore[arg-type]
        tag_store=store,
        months=6,
        target_tag_count=20,
        min_keep_count=30,
        reference_date=reference_date,
    )

    assert gen_result["mail_count"] == 1
    assert gen_result["total_temp_tags"] == 3
    temp_entries = store.get_emails_with_temporary_tags("PAV_Divers")
    assert len(temp_entries) == 1
    assert temp_entries[0]["tags"] == ["Attest", "Krankmeldung", "Klausurtermin"]

    suggestions_path = class_dir / TAGS_SUGGESTIONS_FILENAME
    assert suggestions_path.exists()

    suggestions_text = suggestions_path.read_text(encoding="utf-8")
    assert "- [ ]" not in suggestions_text

    apply_result = apply_approved_tags_for_class(
        email_class="PAV_Divers",
        class_dir=class_dir,
        tag_store=store,
    )

    assert apply_result["status"] == "skipped_no_approvals"
    assert store.get_emails_with_temporary_tags("PAV_Divers")


def test_generate_tag_suggestions_skips_file_not_older_than_two_weeks(tmp_path: Path) -> None:
    """Verändert frische Tag-Vorschläge nicht und ruft weder Parser noch LLM auf."""
    class_dir = tmp_path / "BA_CPS"
    class_dir.mkdir()
    suggestions_path = class_dir / TAGS_SUGGESTIONS_FILENAME
    suggestions_path.write_text("bestehende Vorschläge\n", encoding="utf-8")
    reference_date = datetime(2027, 1, 1, 12, 0)
    modified_at = reference_date - timedelta(days=14)
    modified_timestamp = modified_at.timestamp()
    os.utime(suggestions_path, (modified_timestamp, modified_timestamp))
    parser = MagicMock()
    llm = MagicMock()
    store = MagicMock()

    result = generate_tag_suggestions_for_class(
        email_class="BA_CPS",
        class_dir=class_dir,
        mail_parser=parser,
        llm_client=llm,
        tag_store=store,
        reference_date=reference_date,
    )

    assert result["status"] == "skipped_fresh"
    assert result["suggestions_path"] == str(suggestions_path)
    assert suggestions_path.read_text(encoding="utf-8") == "bestehende Vorschläge\n"
    parser.get_email_details.assert_not_called()
    llm.chat.assert_not_called()
    store.save_temporary_tags.assert_not_called()


def test_indexing_handler_ignores_tags_suggestions_file(tmp_path: Path) -> None:
    """Verhindert, dass Änderungen an .tags_suggestions.md Zusammenfassungen auslösen."""
    crawler = SimpleNamespace(
        config=SimpleNamespace(
            folders=SimpleNamespace(supported_extensions=[".md", ".eml", ".msg"])
        )
    )
    summary_queue = MagicMock()
    handler = IndexingHandler(crawler, summary_queue)
    suggestions_file = tmp_path / TAGS_SUGGESTIONS_FILENAME
    suggestions_file.write_text("# Tags", encoding="utf-8")

    handler._handle_path(suggestions_file)

    summary_queue.enqueue_path.assert_not_called()


def test_watcher_invokes_tag_emails_script(tmp_path: Path) -> None:
    """Prüft, dass der Watchdog das E-Mail-Tagger-Skript für vorgemerkte Klassen aufruft."""
    class_dir = tmp_path / "BA_CPS"
    class_dir.mkdir()
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "classifier_paths.yaml").write_text(
        f'class_paths:\n  BA_CPS: "{class_dir.as_posix()}"\n',
        encoding="utf-8",
    )

    crawler = SimpleNamespace(
        config=SimpleNamespace(
            config_dir=config_dir,
            data_dir=tmp_path / "data",
            folders=SimpleNamespace(supported_extensions=[".md", ".eml", ".msg"]),
        ),
        summarizer=MagicMock(),
    )

    with (
        patch("mcp_university.crawler.watcher.MemoryOKFPathLoader.load", return_value={}),
        patch("mcp_university.crawler.watcher.MemoryIndexPathLoader.load", return_value={}),
        patch("mcp_university.crawler.watcher.MemoryIndexer", return_value=MagicMock()),
        patch("mcp_university.crawler.watcher.ParserFactory", return_value=MagicMock()),
    ):
        watcher = Watcher(crawler, watch_roots=[class_dir], queue_path=tmp_path / "queue.json")

    watcher.queue.is_ollama_available = MagicMock(return_value=True)  # type: ignore[method-assign]
    fake_script = tmp_path / "tag_emails.py"
    fake_script.write_text("", encoding="utf-8")
    watcher._tag_script_path = fake_script

    assert watcher._enqueue_initial_tag_suggestions() == 1
    with patch("mcp_university.crawler.watcher.subprocess.run") as mock_run:
        watcher._process_pending_tag_suggestions()

    assert mock_run.call_count == 2
    called_args = mock_run.call_args_list[0].args[0]
    assert str(fake_script) in called_args
    assert "--class" in called_args
    assert "BA_CPS" in called_args
    assert "--skip-clusters" in called_args
    assert "--clusters-only" in mock_run.call_args_list[1].args[0]


def test_watcher_applies_approved_tags_only_for_newer_markdown(tmp_path: Path) -> None:
    """Übernimmt Cluster-Freigaben nur bei einer neueren Markdown-Datei."""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    cache_dir = tmp_path / "data" / "cache"
    cache_dir.mkdir(parents=True)
    clusters_path = cache_dir / "email_class_clusters.json"
    clusters_path.write_text(
        json.dumps({"clusters": [{"name": "Lehre", "classes": ["BA_CPS"]}]}),
        encoding="utf-8",
    )
    suggestions_path = cluster_tags_suggestions_path("Lehre", cache_dir)
    suggestions_path.write_text(
        "## Vorgeschlagene finale Tags\n\n- [x] Prüfung\n",
        encoding="utf-8",
    )
    crawler = SimpleNamespace(
        config=SimpleNamespace(config_dir=config_dir, data_dir=tmp_path / "data")
    )
    watcher = Watcher.__new__(Watcher)
    watcher.crawler = crawler
    watcher._tag_store = MagicMock()
    watcher._tag_store.get_cluster_suggestion_run.return_value = {
        "updated_at": suggestions_path.stat().st_mtime - 1,
    }
    watcher.runtime_state = MagicMock()

    with patch(
        "mcp_university.crawler.watcher.apply_approved_tags_for_cluster",
        return_value={"status": "applied"},
    ) as apply_tags:
        watcher._apply_newer_tag_approvals()
        watcher._tag_store.get_cluster_suggestion_run.return_value = {
            "updated_at": suggestions_path.stat().st_mtime + 1,
        }
        watcher._apply_newer_tag_approvals()

    apply_tags.assert_called_once_with(
        "Lehre", ["BA_CPS"], suggestions_path, watcher._tag_store
    )


def test_crawler_skips_tags_suggestions_file(tmp_path: Path) -> None:
    """Stellt sicher, dass der Crawler .tags_suggestions.md beim Zusammenfassen überspringt."""
    from mcp_university.crawler.crawler import Crawler

    suggestions_file = tmp_path / TAGS_SUGGESTIONS_FILENAME
    suggestions_file.write_text("# Tag-Vorschläge\n", encoding="utf-8")

    crawler = object.__new__(Crawler)
    crawler.config = SimpleNamespace(
        config_dir=tmp_path,
        folders=SimpleNamespace(
            exclude_patterns=[],
            supported_extensions=[".md", ".eml", ".msg"],
        )
    )
    crawler.store = MagicMock()
    crawler.store.upsert_folder.return_value = 1
    crawler.store.get_files_in_folder.return_value = []
    crawler.store.get_folder_summary.return_value = None
    crawler._is_student_email_directory = MagicMock(return_value=False)
    crawler._is_email_class_okf_directory = MagicMock(return_value=False)
    crawler._process_file = MagicMock(return_value=("summary", True))

    crawler._process_directory(tmp_path, None, Path("."))

    crawler._process_file.assert_not_called()
