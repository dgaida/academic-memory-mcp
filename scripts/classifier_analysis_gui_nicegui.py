"""NiceGUI-Oberfläche zur Analyse von Trainings- und Testklassifikationen."""

import argparse
import logging
import os
import platform
import subprocess
from pathlib import Path
from typing import Any

import yaml
from nicegui import run, ui

from email_classifier.analysis import (
    DatasetEvaluation,
    evaluate_dataset,
    get_dataset_embedding_cache_path,
)
from email_classifier.engine import EmailClassifier, resolve_model_path
from mcp_university.config import get_config

logger = logging.getLogger(__name__)


def load_dataset_paths(config_path: Path) -> dict[str, Path]:
    """Lädt Trainings- und Testpfad aus der Dataset-Konfiguration.

    Args:
        config_path: Pfad zu ``train_test_folders.yaml``.

    Returns:
        Zuordnung der deutschen Auswahlnamen zu den konfigurierten Verzeichnissen.

    Raises:
        ValueError: Wenn ein erforderlicher Pfad in der Konfiguration fehlt.
    """
    with config_path.open("r", encoding="utf-8") as config_file:
        config_data = yaml.safe_load(config_file) or {}
    if not config_data.get("train_path") or not config_data.get("test_path"):
        raise ValueError(f"train_path oder test_path fehlt in {config_path}.")
    return {
        "Trainingsdatensatz": Path(config_data["train_path"]),
        "Testdatensatz": Path(config_data["test_path"]),
    }


def build_class_chart_options(evaluation: DatasetEvaluation) -> dict[str, Any]:
    """Erzeugt ECharts-Optionen für die Güte je Klasse.

    Args:
        evaluation: Auswertung des aktuell gewählten Datensatzes.

    Returns:
        ECharts-Konfiguration mit Precision, Recall und F1-Wert.
    """
    metrics = sorted(evaluation.class_metrics, key=lambda item: item["f1_score"])
    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"data": ["Precision", "Recall", "F1"]},
        "grid": {"left": 220, "right": 30, "bottom": 40, "containLabel": False},
        "xAxis": {"type": "value", "min": 0, "max": 1},
        "yAxis": {"type": "category", "data": [item["class_name"] for item in metrics]},
        "series": [
            {"name": "Precision", "type": "bar", "data": [item["precision"] for item in metrics]},
            {"name": "Recall", "type": "bar", "data": [item["recall"] for item in metrics]},
            {"name": "F1", "type": "bar", "data": [item["f1_score"] for item in metrics]},
        ],
    }


def build_confusion_chart_options(evaluation: DatasetEvaluation) -> dict[str, Any]:
    """Erzeugt ECharts-Optionen für eine interaktive Konfusionsmatrix.

    Args:
        evaluation: Auswertung des aktuell gewählten Datensatzes.

    Returns:
        ECharts-Konfiguration einer Heatmap.
    """
    heatmap_data = [
        [predicted_index, actual_index, value]
        for actual_index, row in enumerate(evaluation.confusion_matrix)
        for predicted_index, value in enumerate(row)
    ]
    maximum = max((cell[2] for cell in heatmap_data), default=0)
    return {
        "tooltip": {"position": "top"},
        "grid": {"height": "65%", "top": "8%", "left": 180, "right": 50},
        "xAxis": {"type": "category", "data": evaluation.class_names, "name": "Vorhergesagt", "axisLabel": {"rotate": 45}},
        "yAxis": {"type": "category", "data": evaluation.class_names, "name": "Tatsächlich"},
        "visualMap": {"min": 0, "max": maximum, "calculable": True, "orient": "horizontal", "left": "center", "bottom": 0},
        "series": [{"name": "E-Mails", "type": "heatmap", "data": heatmap_data, "label": {"show": True}}],
    }


def open_email_file(file_path: str) -> None:
    """Öffnet eine E-Mail-Datei mit der Standardanwendung.

    Args:
        file_path: Absoluter Pfad zur E-Mail-Datei.

    Returns:
        None.
    """
    resolved_path = Path(file_path)
    if not resolved_path.exists():
        ui.notify(f"Datei nicht gefunden: {resolved_path}", type="negative")
        return
    if platform.system() == "Windows":
        os.startfile(str(resolved_path))
    elif platform.system() == "Darwin":
        subprocess.run(["open", str(resolved_path)], check=False)
    else:
        subprocess.run(["xdg-open", str(resolved_path)], check=False)


def create_page(model_path: Path, dataset_paths: dict[str, Path]) -> None:
    """Erstellt die Analyse-Seite und bindet alle Interaktionen.

    Args:
        model_path: Pfad zum gespeicherten Klassifikator.
        dataset_paths: Auswahlbare Trainings- und Testverzeichnisse.

    Returns:
        None.
    """
    state: dict[str, Any] = {"evaluation": None, "selected_file_path": None}

    ui.page_title("Klassifikator-Analyse")
    with ui.header().classes("items-center justify-between"):
        ui.label("E-Mail-Klassifikator: Datensatzanalyse").classes("text-h5")
        ui.label(f"Modell: {model_path}").classes("text-caption")

    with ui.column().classes("w-full max-w-screen-2xl mx-auto p-4 gap-4"):
        with ui.card().classes("w-full"):
            with ui.row().classes("w-full items-end gap-4"):
                dataset_select = ui.select(
                    list(dataset_paths),
                    value="Testdatensatz",
                    label="Datensatz",
                ).classes("w-64")
                analyze_button = ui.button("Datensatz auswerten", icon="analytics")
                progress = ui.spinner(size="lg").set_visibility(False)
            status_label = ui.label("Noch keine Auswertung geladen.").classes("text-caption")

        summary_container = ui.row().classes("w-full gap-4")
        charts_container = ui.row().classes("w-full items-start gap-4")

        with ui.card().classes("w-full"):
            ui.label("Datenpunkte").classes("text-h6")
            with ui.row().classes("items-end gap-4"):
                errors_only = ui.checkbox("Nur Fehlklassifikationen", value=True)
                class_filter = ui.select(["Alle Klassen"], value="Alle Klassen", label="Tatsächliche Klasse").classes("w-72")
            table = ui.table(
                columns=[
                    {"name": "file_name", "label": "Datei", "field": "file_name", "align": "left", "sortable": True},
                    {"name": "actual_class", "label": "Tatsächlich", "field": "actual_class", "sortable": True},
                    {"name": "predicted_class", "label": "Vorhergesagt", "field": "predicted_class", "sortable": True},
                    {"name": "confidence_display", "label": "Konfidenz", "field": "confidence_display", "sortable": True},
                    {"name": "result", "label": "Ergebnis", "field": "result", "sortable": True},
                ],
                rows=[],
                row_key="id",
                pagination={"rowsPerPage": 25},
            ).classes("w-full").props("dense flat bordered")
            with ui.row().classes("w-full"):
                detail_label = ui.label("Zeile auswählen, um Details zu sehen.").classes("text-subtitle1")
                open_button = ui.button("In Outlook öffnen", icon="open_in_new").set_visibility(False)
            detail_text = ui.textarea(label="Formatierter Modell-Input").props("readonly autogrow").classes("w-full")

    def refresh_rows() -> None:
        """Aktualisiert die Tabelle entsprechend der aktiven Filter."""
        evaluation = state["evaluation"]
        if evaluation is None:
            return
        selected_class = class_filter.value
        filtered_rows = [
            {
                **row,
                "confidence_display": f"{row['confidence']:.2%}",
                "result": "Richtig" if row["correct"] else "Falsch",
            }
            for row in evaluation.rows
            if (not errors_only.value or not row["correct"])
            and (selected_class == "Alle Klassen" or row["actual_class"] == selected_class)
        ]
        table.rows = filtered_rows
        table.update()

    def show_row(event: Any) -> None:
        """Zeigt Details zum ausgewählten Datenpunkt an."""
        row = event.args[1] if isinstance(event.args, list) and len(event.args) > 1 else event.args
        if not isinstance(row, dict):
            return
        detail_label.text = f"{row['file_name']}: {row['actual_class']} → {row['predicted_class']}"
        detail_text.value = row["text"]
        open_button.set_visibility(True)
        state["selected_file_path"] = row["file_path"]

    async def analyze() -> None:
        """Lädt Modell und ausgewählten Datensatz außerhalb des UI-Threads."""
        progress.set_visibility(True)
        analyze_button.disable()
        status_label.text = "Modell und E-Mails werden ausgewertet …"
        try:
            selected_path = dataset_paths[dataset_select.value]
            dataset_kind = "train" if dataset_select.value == "Trainingsdatensatz" else "test"

            def perform_evaluation() -> DatasetEvaluation:
                """Lädt das Modell und wertet den ausgewählten Datensatz mit Cache aus.

                Returns:
                    Vollständige Auswertung des ausgewählten Datensatzes.
                """
                classifier = EmailClassifier()
                classifier.load(model_path)
                embedding_cache_path = (
                    get_dataset_embedding_cache_path(
                        model_path,
                        classifier.embedding_model_name,
                        dataset_kind,
                    )
                    if classifier.method == "transformer" and classifier.uses_ollama_embeddings
                    else None
                )
                if embedding_cache_path is not None:
                    logger.info(
                        f"Nutze {dataset_kind}-Embedding-Cache: {embedding_cache_path}"
                    )
                return evaluate_dataset(
                    classifier,
                    selected_path,
                    embedding_cache_path=embedding_cache_path,
                )

            evaluation = await run.io_bound(perform_evaluation)
            state["evaluation"] = evaluation
            summary_container.clear()
            with summary_container:
                with ui.card().classes("grow"):
                    ui.label("Genauigkeit").classes("text-caption")
                    ui.label(f"{evaluation.accuracy:.2%}").classes("text-h4")
                with ui.card().classes("grow"):
                    ui.label("Datenpunkte").classes("text-caption")
                    ui.label(str(len(evaluation.rows))).classes("text-h4")
                with ui.card().classes("grow"):
                    ui.label("Fehlklassifikationen").classes("text-caption")
                    ui.label(str(sum(not row["correct"] for row in evaluation.rows))).classes("text-h4")
                with ui.card().classes("grow"):
                    ui.label("Klassen").classes("text-caption")
                    ui.label(str(len(evaluation.class_metrics))).classes("text-h4")
            charts_container.clear()
            with charts_container:
                with ui.card().classes("w-full xl:w-[48%]"):
                    ui.label("Güte je Klasse").classes("text-h6")
                    ui.echart(build_class_chart_options(evaluation)).classes("w-full h-[650px]")
                with ui.card().classes("w-full xl:w-[48%]"):
                    ui.label("Konfusionsmatrix").classes("text-h6")
                    ui.echart(build_confusion_chart_options(evaluation)).classes("w-full h-[650px]")
            class_filter.options = ["Alle Klassen"] + sorted(item["class_name"] for item in evaluation.class_metrics)
            class_filter.value = "Alle Klassen"
            class_filter.update()
            refresh_rows()
            status_label.text = f"{len(evaluation.rows)} E-Mails aus {selected_path} ausgewertet."
        except Exception as error:
            logger.exception("Datensatz konnte nicht ausgewertet werden.")
            status_label.text = f"Fehler: {error}"
            ui.notify(str(error), type="negative", timeout=10000)
        finally:
            progress.set_visibility(False)
            analyze_button.enable()

    analyze_button.on_click(analyze)
    open_button.on_click(
        lambda: open_email_file(state["selected_file_path"])
        if state["selected_file_path"]
        else None
    )
    errors_only.on_value_change(lambda _: refresh_rows())
    class_filter.on_value_change(lambda _: refresh_rows())
    table.on("rowClick", show_row)


def main() -> None:
    """Liest CLI-Optionen und startet die NiceGUI-Anwendung."""
    parser = argparse.ArgumentParser(description="Analysiert Trainings- und Testdaten in NiceGUI.")
    parser.add_argument("--model-path", default="data/email_classifier.pkl", help="Basispfad des Modells.")
    parser.add_argument("--method", choices=["transformer", "xgboost", "randomforest"], default="transformer")
    parser.add_argument("--mode", choices=["tfidf", "embedding", "combined"], default="combined")
    parser.add_argument("--config", default=None, help="Pfad zu train_test_folders.yaml.")
    parser.add_argument("--host", default="127.0.0.1", help="Host der NiceGUI-Anwendung.")
    parser.add_argument("--port", type=int, default=8091, help="Port der NiceGUI-Anwendung.")
    args = parser.parse_args()

    config = get_config()
    dataset_config_path = Path(args.config) if args.config else config.config_dir / "train_test_folders.yaml"
    dataset_paths = load_dataset_paths(dataset_config_path)
    model_path = resolve_model_path(args.model_path, args.method, args.mode)
    create_page(model_path, dataset_paths)
    ui.run(host=args.host, port=args.port, title="Klassifikator-Analyse", reload=False)


if __name__ in {"__main__", "__mp_main__"}:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    main()
