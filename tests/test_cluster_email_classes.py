"""Unit-Tests für das E-Mail-Klassen-Clustering-Skript."""

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

from scripts.cluster_email_classes import (
    build_clustering_prompt,
    extract_overview_sections,
    find_memory_summary_files,
    find_parallel_summary_file,
    format_markdown_report,
    load_owner_profile,
    load_class_paths,
    load_class_summary_cache,
    parse_clustering_response,
    prepare_cached_class_summaries,
    prepare_class_summaries,
    save_class_summary_cache,
    validate_clustering,
)


def test_build_clustering_prompt_uses_owner_roles() -> None:
    """Prüft, dass Funktionen des Tool-Owners die Clusterbildung leiten."""
    prompt = build_clustering_prompt(
        [{"class_name": "PAV_Divers", "overview": "Prüfungsangelegenheiten"}],
        num_clusters=1,
        owner_profile="Rolle: Vorsitz des Prüfungsausschusses",
    )

    assert "ROLLENKONTEXT DES TOOL-OWNERS" in prompt
    assert "Vorsitz des Prüfungsausschusses" in prompt
    assert "passende fachliche Cluster begünstigen" in prompt


def test_load_owner_profile_uses_configured_profiles_dir(tmp_path: Path) -> None:
    """Lädt den Owner-Steckbrief ausschließlich aus dem konfigurierten Pfad."""
    profile_path = tmp_path / "owner@example.org.md"
    profile_path.write_text("Rolle: Dekan", encoding="utf-8")
    config = MagicMock()
    config.profiles_dir = tmp_path
    config.user.email = "owner@example.org"
    config.user.emails = ["owner@example.org"]

    assert load_owner_profile(config) == "Rolle: Dekan"


def test_load_class_paths(tmp_path: Path) -> None:
    """Prüft das Einlesen von ``class_paths`` aus einer YAML-Datei."""
    config_file = tmp_path / "classifier_paths.yaml"
    config_file.write_text(
        'class_paths:\n  BA_CPS: "D:/Test/BA_CPS/EMailArchiv"\n',
        encoding="utf-8",
    )

    result = load_class_paths(config_file)
    assert result == {"BA_CPS": Path("D:/Test/BA_CPS/EMailArchiv")}


def test_find_parallel_summary_file_case_insensitive(tmp_path: Path) -> None:
    """Prüft das Auffinden von ``.<ordner>_summary.md`` unabhängig von Groß-/Kleinschreibung."""
    class_folder = tmp_path / "BachelorThesen"
    class_folder.mkdir()
    summary_file = tmp_path / ".bachelorthesen_summary.md"
    summary_file.write_text("# Gesamtübersicht\nTest", encoding="utf-8")

    found = find_parallel_summary_file(class_folder)
    assert found == summary_file


def test_find_parallel_summary_file_without_leading_dot(tmp_path: Path) -> None:
    """Prüft den Fallback ohne führenden Punkt bei parallelen Summary-Dateien."""
    class_folder = tmp_path / "EMailArchiv"
    class_folder.mkdir()
    summary_file = tmp_path / "EMailArchiv_summary.md"
    summary_file.write_text("# Gesamtübersicht\nFallback", encoding="utf-8")

    found = find_parallel_summary_file(class_folder)
    assert found == summary_file


def test_extract_overview_sections_multiple() -> None:
    """Prüft die Extraktion mehrerer ``Gesamtübersicht``-Abschnitte aus einer Datei."""
    markdown = (
        "# Ordner: a\n"
        "# Hauptthema\nThema A\n"
        "# Gesamtübersicht\nÜbersicht A.\n\n"
        "***\n\n"
        "# Ordner: b\n"
        "## Gesamtübersicht\nÜbersicht B.\n"
        "## Wichtige Dokumente\nDoku B.\n"
    )

    extracted = extract_overview_sections(markdown)
    assert "Übersicht A." in extracted
    assert "Übersicht B." in extracted
    assert "Thema A" not in extracted
    assert "Doku B." not in extracted


def test_extract_overview_sections_returns_empty_when_missing() -> None:
    """Prüft, dass ein leerer String zurückgegeben wird, wenn kein passender Abschnitt existiert."""
    markdown = "# Ordner: x\n# Details\nNur Rohtext ohne Übersicht.\n"
    assert extract_overview_sections(markdown) == ""


def test_prepare_class_summaries_uses_llm_fallback(tmp_path: Path) -> None:
    """Prüft den LLM-Fallback für Dateien ohne Abschnitt ``Gesamtübersicht``."""
    with_overview_dir = tmp_path / "ModuleA" / "EMailArchiv"
    with_overview_dir.mkdir(parents=True)
    (with_overview_dir.parent / ".emailarchiv_summary.md").write_text(
        "# Hauptthema\nIgnored\n# Gesamtübersicht\nLehrmodul zu KI.\n",
        encoding="utf-8",
    )

    without_overview_dir = tmp_path / "ModuleB" / "EMailArchiv"
    without_overview_dir.mkdir(parents=True)
    (without_overview_dir.parent / ".emailarchiv_summary.md").write_text(
        "# Ordner: emailarchiv\nKorrespondenz zur Forschung im Labor.\n",
        encoding="utf-8",
    )

    missing_dir = tmp_path / "ModuleC" / "EMailArchiv"
    missing_dir.mkdir(parents=True)

    mock_llm = MagicMock()
    mock_llm.chat.return_value = {
        "message": {"content": "Forschungsbezogene Laborkorrespondenz."}
    }

    prepared, missing = prepare_class_summaries(
        class_paths={
            "ModuleA": with_overview_dir,
            "ModuleB": without_overview_dir,
            "ModuleC": missing_dir,
        },
        llm=mock_llm,
    )

    assert len(prepared) == 2
    assert missing == ["ModuleC"]
    assert prepared[0]["source"] == "gesamtuebersicht"
    assert prepared[0]["overview"] == "Lehrmodul zu KI."
    assert prepared[1]["source"] == "llm_fallback"
    assert prepared[1]["overview"] == "Forschungsbezogene Laborkorrespondenz."
    assert mock_llm.chat.call_count == 1


def test_prepare_class_summaries_adds_memory_summary_to_prompt(tmp_path: Path) -> None:
    """Übergibt alle ``.Memory_summary.md``-Inhalte einer Klasse an das Cluster-LLM."""
    class_folder = tmp_path / "Lehre" / "EMailArchiv"
    memory_folder = class_folder / "Memory"
    nested_memory_folder = class_folder / "Semester" / "Memory"
    memory_folder.mkdir(parents=True)
    nested_memory_folder.mkdir(parents=True)
    (class_folder.parent / ".emailarchiv_summary.md").write_text(
        "# Gesamtübersicht\nLehrkommunikation.",
        encoding="utf-8",
    )
    first_memory = memory_folder / ".Memory_summary.md"
    second_memory = nested_memory_folder / ".Memory_summary.md"
    first_memory.write_text("Prüfungsregeln und Fristen.", encoding="utf-8")
    second_memory.write_text("Modulziele und Lehrinhalte.", encoding="utf-8")

    prepared, missing = prepare_class_summaries({"Lehre": class_folder}, llm=None)
    prompt = build_clustering_prompt(prepared, num_clusters=1)

    assert missing == []
    assert set(find_memory_summary_files(class_folder)) == {
        first_memory.resolve(),
        second_memory.resolve(),
    }
    assert "Prüfungsregeln und Fristen." in prompt
    assert "Modulziele und Lehrinhalte." in prompt
    assert "Memory-Zusammenfassung" in prompt


def test_build_parse_and_validate_clustering() -> None:
    """Prüft Prompt-Bau, JSON-Parsing aus Code-Fence und Validierung inklusive Divers-Fallback."""
    summaries = [
        {"class_name": "BA_CPS", "overview": "Vorlesung Cyber-Physical Systems."},
        {"class_name": "Privat", "overview": "Private E-Mails."},
        {"class_name": "Unbekannt", "overview": "Sonstige Mails."},
    ]
    prompt = build_clustering_prompt(summaries, num_clusters=8)
    assert "genau 8" in prompt
    assert '"BA_CPS"' in prompt
    assert "Lehre" in prompt

    raw_response = (
        "Hier ist das Ergebnis:\n```json\n"
        + json.dumps(
            {
                "clusters": [
                    {
                        "name": "Lehre",
                        "description": "Lehrveranstaltungen",
                        "classes": ["BA_CPS", "BA_CPS", "FantasieKlasse"],
                    },
                    {
                        "name": "Privates",
                        "description": "Private Korrespondenz",
                        "classes": ["Privat"],
                    },
                ]
            },
            ensure_ascii=False,
        )
        + "\n```"
    )
    parsed = parse_clustering_response(raw_response)
    validated, report = validate_clustering(
        clustering_result=parsed,
        expected_classes=["BA_CPS", "Privat", "Unbekannt"],
        num_clusters=2,
        assign_missing_to_divers=True,
    )

    assert report["duplicate_classes_removed"] == ["BA_CPS"]
    assert report["unknown_classes_removed"] == ["FantasieKlasse"]
    assert report["missing_from_llm"] == ["Unbekannt"]
    divers_cluster = next(
        cluster for cluster in validated["clusters"] if cluster["name"] == "Divers"
    )
    assert divers_cluster["classes"] == ["Unbekannt"]

    markdown = format_markdown_report(
        clustering=validated,
        missing_summary_classes=["Booking"],
        model_name="gemma4:e4b",
    )
    assert "# Clustering der E-Mail-Klassen" in markdown
    assert "- Booking" in markdown


def test_class_summary_cache_is_reused_before_two_months(tmp_path: Path) -> None:
    """Verwendet einen vollständigen, weniger als 60 Tage alten Cache unverändert."""
    cache_path = tmp_path / "email_class_descriptions.json"
    summaries = [
        {
            "class_name": "Lehre",
            "overview": "Lehrveranstaltungen.",
            "memory_summary": "",
            "memory_summary_files": [],
        }
    ]
    save_class_summary_cache(cache_path, ["Lehre"], summaries, [])

    loaded = load_class_summary_cache(cache_path, ["Lehre"])

    assert loaded == (summaries, [])


def test_class_summary_cache_expires_after_two_months(tmp_path: Path) -> None:
    """Verwirft den Cache nach 60 Tagen."""
    cache_path = tmp_path / "email_class_descriptions.json"
    save_class_summary_cache(cache_path, ["Lehre"], [], ["Lehre"])
    now = datetime.now(timezone.utc)
    old_timestamp = (now - timedelta(days=60)).timestamp()
    os.utime(cache_path, (old_timestamp, old_timestamp))

    assert load_class_summary_cache(cache_path, ["Lehre"], now=now) is None


def test_class_summary_cache_is_invalidated_for_changed_classes(tmp_path: Path) -> None:
    """Verwirft den Cache, sobald eine konfigurierte Klasse hinzukommt oder wegfällt."""
    cache_path = tmp_path / "email_class_descriptions.json"
    save_class_summary_cache(cache_path, ["Lehre"], [], ["Lehre"])

    assert load_class_summary_cache(cache_path, ["Lehre", "Forschung"]) is None


def test_prepare_cached_class_summaries_avoids_repeated_llm_call(
    tmp_path: Path,
) -> None:
    """Erstellt eine LLM-Kurzbeschreibung nur beim ersten Cache-Aufbau."""
    class_folder = tmp_path / "Lehre" / "EMailArchiv"
    class_folder.mkdir(parents=True)
    (class_folder.parent / ".emailarchiv_summary.md").write_text(
        "# Details\nKorrespondenz zu einer Lehrveranstaltung.",
        encoding="utf-8",
    )
    cache_path = tmp_path / "cache" / "email_class_descriptions.json"
    mock_llm = MagicMock()
    mock_llm.chat.return_value = {
        "message": {"content": "Korrespondenz zu einer Lehrveranstaltung."}
    }

    first_result = prepare_cached_class_summaries(
        {"Lehre": class_folder}, mock_llm, cache_path
    )
    second_result = prepare_cached_class_summaries(
        {"Lehre": class_folder}, mock_llm, cache_path
    )

    assert first_result == second_result
    assert mock_llm.chat.call_count == 1
