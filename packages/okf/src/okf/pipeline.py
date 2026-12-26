import hashlib
import json
import shutil
from pathlib import Path

from okf.config import OKFConfig
from okf.parser import parse_pdfs_with_liteparse
from okf.extractor import load_spec, extract_knowledge
from okf.writer import (
    write_concept,
    write_entity,
    write_definition,
    write_table,
    create_index
)

BUILD_STATE_FILENAME = ".okf-build-state.json"


def _file_fingerprint(file_path: Path) -> str:
    """Berechnet einen stabilen Fingerabdruck für eine Eingabedatei.

    Args:
        file_path: Zu lesende Datei.

    Returns:
        Der SHA-256-Fingerabdruck des Datei-Inhalts.
    """
    return hashlib.sha256(file_path.read_bytes()).hexdigest()


def _source_manifest(pdf_dir: Path) -> dict[str, str]:
    """Erstellt ein Manifest aller PDFs des aktuellen Eingabestands.

    Args:
        pdf_dir: Wurzelverzeichnis der PDF-Eingaben.

    Returns:
        Zuordnung relativer PDF-Pfade zu SHA-256-Fingerabdrücken.
    """
    return {
        pdf_file.relative_to(pdf_dir).as_posix(): _file_fingerprint(pdf_file)
        for pdf_file in sorted(pdf_dir.rglob("*.pdf"))
    }


def _write_build_state(state_path: Path, state: dict[str, object]) -> None:
    """Schreibt den Checkpoint atomar auf die Festplatte.

    Args:
        state_path: Zieldatei des Checkpoints.
        state: Zu speichernder Build-Status.

    Returns:
        None
    """
    temporary_path = state_path.with_suffix(".tmp")
    temporary_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    temporary_path.replace(state_path)


def _reset_staging_directory(config: OKFConfig) -> None:
    """Entfernt einen veralteten Zwischenstand vor einem neuen Eingabestand.

    Args:
        config: Konfiguration des aktuellen OKF-Builds.

    Returns:
        None
    """
    for directory in (
        config.document_dir,
        config.concept_dir,
        config.entity_dir,
        config.definition_dir,
        config.table_dir,
    ):
        if directory.exists():
            shutil.rmtree(directory)


def run_okf_pipeline(config: OKFConfig) -> None:
    """Run the complete OKF pipeline.

    Args:
        config: OKFConfig instance.
    """
    config.concept_dir.mkdir(parents=True, exist_ok=True)
    config.entity_dir.mkdir(parents=True, exist_ok=True)
    state_path = config.okf_dir / BUILD_STATE_FILENAME
    sources = _source_manifest(config.pdf_dir)
    state: dict[str, object] = {"sources": sources, "completed_documents": []}

    if state_path.exists():
        try:
            previous_state = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            previous_state = {}
        if previous_state.get("sources") == sources:
            state = previous_state
        else:
            _reset_staging_directory(config)
            config.concept_dir.mkdir(parents=True, exist_ok=True)
            config.entity_dir.mkdir(parents=True, exist_ok=True)
    _write_build_state(state_path, state)

    # Step 1: Parse PDFs
    parse_pdfs_with_liteparse(config.pdf_dir, config.document_dir)

    # Step 2: Load Specification
    spec = load_spec(config.spec_file)

    # Step 3: Extract & Write
    generated_by = f"okf-extractor/{config.llm}" if config.llm else None

    if config.document_dir.exists():
        for md_file in config.document_dir.rglob("*.md"):
            print("Processing:", md_file.name)
            relative_document = md_file.relative_to(config.document_dir).as_posix()
            completed_documents = state.setdefault("completed_documents", [])
            if relative_document in completed_documents:
                print("Skipping completed:", md_file.name)
                continue
            markdown = md_file.read_text(encoding="utf-8")

            try:
                knowledge = extract_knowledge(markdown, md_file.name, spec, config)

                for concept in knowledge.get("concepts", []):
                    write_concept(concept, md_file.name, config.concept_dir, generated_by=generated_by, config=config)

                for entity in knowledge.get("entities", []):
                    write_entity(entity, md_file.name, config.entity_dir, generated_by=generated_by, config=config)

                for definition in knowledge.get("definitions", []):
                    write_definition(definition, md_file.name, config.definition_dir, generated_by=generated_by, config=config)

                for table in knowledge.get("tables", []):
                    write_table(table, md_file.name, config.table_dir, generated_by=generated_by, config=config)

                completed_documents.append(relative_document)
                _write_build_state(state_path, state)

            except Exception as exc:
                print(f"ERROR processing knowledge from {md_file.name}: {exc}")
                raise RuntimeError(f"OKF extraction failed for document: {md_file.name}") from exc

    # Step 4: Create index
    create_index(
        config.okf_dir,
        config.document_dir,
        config.concept_dir,
        config.entity_dir,
        config.definition_dir,
        config.table_dir
    )
