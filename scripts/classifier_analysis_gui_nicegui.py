"""NiceGUI-Oberfläche zur Analyse von Trainings- und Testklassifikationen."""

import argparse
import logging
import os
import platform
import shutil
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
from mcp_university.utils.email_label_manifest import EmailLabelManifest
from mcp_university.utils.email_search import EmailSearchEngine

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


def open_email_in_explorer(file_path: str) -> None:
    """Öffnet den Dateimanager und markiert nach Möglichkeit die E-Mail-Datei.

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
        subprocess.run(
            ["explorer", "/select,", str(resolved_path.resolve())],
            check=False,
        )
    elif platform.system() == "Darwin":
        subprocess.run(["open", "-R", str(resolved_path.resolve())], check=False)
    else:
        subprocess.run(["xdg-open", str(resolved_path.resolve().parent)], check=False)


def select_initial_secondary_label(
    predicted_label: str | None,
    existing_secondary_label: str | None,
    available_labels: list[str],
) -> str | None:
    """Bestimmt die Vorauswahl im Zweitlabel-Dialog.

    Die Klassifikatorvorhersage hat Vorrang. Ist sie nicht als Zweitlabel
    zulässig, wird ein bereits gespeichertes Zweitlabel beibehalten.

    Args:
        predicted_label: Vom Klassifikator vorhergesagte Klasse.
        existing_secondary_label: Bereits im Manifest gespeichertes Zweitlabel.
        available_labels: Als Zweitlabel zulässige Klassen.

    Returns:
        Vorausgewähltes Zweitlabel oder ``None``.
    """
    if predicted_label in available_labels:
        return predicted_label
    if existing_secondary_label in available_labels:
        return existing_secondary_label
    return None


def build_analysis_table_row(
    row: dict[str, Any],
    label_manifest: EmailLabelManifest,
) -> dict[str, Any]:
    """Ergänzt eine Analysezeile um Anzeige- und Zweitlabelwerte.

    Args:
        row: Rohzeile aus der Datensatzauswertung.
        label_manifest: Manifest mit den manuell bestätigten Zweitlabels.

    Returns:
        Für die NiceGUI-Tabelle aufbereitete Zeile. Ohne Zweitlabel ist das
        Feld ``secondary_label`` eine leere Zeichenkette.
    """
    return {
        **row,
        "secondary_label": label_manifest.get_secondary_label(row["file_path"]) or "",
        "confidence_display": f"{row['confidence']:.2%}",
        "result": "Richtig" if row["correct"] else "Falsch",
    }


def move_test_email_to_training(
    file_path: str | Path,
    test_dataset_path: Path,
    training_dataset_path: Path,
    actual_class: str,
) -> Path:
    """Verschiebt eine Test-Mail unter Beibehaltung ihrer Unterstruktur ins Training.

    Args:
        file_path: Zu verschiebende E-Mail-Datei aus dem Testdatensatz.
        test_dataset_path: Wurzelverzeichnis des Testdatensatzes.
        training_dataset_path: Wurzelverzeichnis des Trainingsdatensatzes.
        actual_class: Tatsächliche Klasse der E-Mail.

    Returns:
        Zielpfad der verschobenen E-Mail im Trainingsdatensatz.

    Raises:
        FileNotFoundError: Wenn die ausgewählte Quelldatei nicht mehr existiert.
        FileExistsError: Wenn am Ziel bereits eine gleichnamige Datei existiert.
        ValueError: Wenn Klasse oder Quelldatei außerhalb des Testdatensatzes liegen.
    """
    if (
        not actual_class
        or actual_class in {".", ".."}
        or Path(actual_class).name != actual_class
    ):
        raise ValueError(f"Ungültiger Klassenname: {actual_class}")

    source_path = Path(file_path).resolve(strict=True)
    test_class_path = (test_dataset_path / actual_class).resolve()
    try:
        relative_path = source_path.relative_to(test_class_path)
    except ValueError as error:
        raise ValueError(
            f"Die Datei liegt nicht in der Testklasse '{actual_class}': {source_path}"
        ) from error

    destination_path = (
        training_dataset_path.resolve() / actual_class / relative_path
    )
    if destination_path.exists():
        raise FileExistsError(f"Zieldatei existiert bereits: {destination_path}")
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source_path), str(destination_path))
    logger.info(
        "Fehlklassifizierte Test-Mail ins Training verschoben: %s -> %s",
        source_path,
        destination_path,
    )
    return destination_path


def move_email_to_class(
    file_path: str | Path,
    dataset_path: Path,
    source_class: str,
    target_class: str,
) -> Path:
    """Verschiebt eine E-Mail innerhalb eines Datensatzes in eine andere Klasse.

    Unterordner unterhalb der Quellklasse, beispielsweise ``Inbox`` oder
    ``SentItems``, bleiben im Ziel erhalten.

    Args:
        file_path: Zu verschiebende E-Mail-Datei.
        dataset_path: Wurzelverzeichnis des Trainings- oder Testdatensatzes.
        source_class: Bisheriges Klassenlabel der E-Mail.
        target_class: Korrigiertes Klassenlabel der E-Mail.

    Returns:
        Zielpfad der verschobenen E-Mail in der korrigierten Klasse.

    Raises:
        FileNotFoundError: Wenn die ausgewählte Quelldatei nicht mehr existiert.
        FileExistsError: Wenn am Ziel bereits eine gleichnamige Datei existiert.
        ValueError: Wenn ein Klassenname ungültig ist, beide Klassen identisch
            sind oder die Datei außerhalb der Quellklasse liegt.
    """
    for class_name in (source_class, target_class):
        if (
            not class_name
            or class_name in {".", ".."}
            or Path(class_name).name != class_name
        ):
            raise ValueError(f"Ungültiger Klassenname: {class_name}")
    if source_class == target_class:
        raise ValueError("Quell- und Zielklasse müssen unterschiedlich sein.")

    source_path = Path(file_path).resolve(strict=True)
    source_class_path = (dataset_path / source_class).resolve()
    try:
        relative_path = source_path.relative_to(source_class_path)
    except ValueError as error:
        raise ValueError(
            f"Die Datei liegt nicht in der Quellklasse '{source_class}': "
            f"{source_path}"
        ) from error

    destination_path = dataset_path.resolve() / target_class / relative_path
    if destination_path.exists():
        raise FileExistsError(f"Zieldatei existiert bereits: {destination_path}")
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source_path), str(destination_path))
    logger.info(
        "E-Mail innerhalb des Datensatzes neu gelabelt: %s -> %s",
        source_path,
        destination_path,
    )
    return destination_path


def create_page(model_path: Path, dataset_paths: dict[str, Path]) -> None:
    """Erstellt die Analyse-Seite und bindet alle Interaktionen.

    Args:
        model_path: Pfad zum gespeicherten Klassifikator.
        dataset_paths: Auswahlbare Trainings- und Testverzeichnisse.

    Returns:
        None.
    """
    label_manifest = EmailLabelManifest()
    email_search_engine = EmailSearchEngine()
    state: dict[str, Any] = {
        "evaluation": None,
        "selected_file_path": None,
        "selected_row": None,
        "expanded_chart": None,
        "evaluated_dataset_name": None,
        "is_analyzing": False,
    }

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
                refresh_button = ui.button(
                    "Jetzt aktualisieren",
                    icon="refresh",
                ).set_visibility(False)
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
                    {"name": "secondary_label", "label": "Zweitlabel", "field": "secondary_label", "sortable": True},
                    {"name": "confidence_display", "label": "Konfidenz", "field": "confidence_display", "sortable": True},
                    {"name": "result", "label": "Ergebnis", "field": "result", "sortable": True},
                ],
                rows=[],
                row_key="id",
                pagination={"rowsPerPage": 25},
            ).classes("w-full").props("dense flat bordered")
            with ui.row().classes("w-full"):
                detail_label = ui.label("Zeile auswählen, um Details zu sehen.").classes("text-subtitle1")
                explorer_button = ui.button(
                    "Im Explorer öffnen",
                    icon="folder_open",
                ).set_visibility(False)
                open_button = ui.button("In Outlook öffnen", icon="open_in_new").set_visibility(False)
                move_button = ui.button(
                    "In Trainingsdatensatz verschieben",
                    icon="drive_file_move",
                    color="warning",
                ).set_visibility(False)
                relabel_button = ui.button(
                    "Klasse ändern",
                    icon="label",
                    color="primary",
                ).set_visibility(False)
                secondary_label_button = ui.button(
                    "Zweitlabel festlegen",
                    icon="sell",
                    color="secondary",
                ).set_visibility(False)
            detail_text = ui.textarea(label="Formatierter Modell-Input").props("readonly autogrow").classes("w-full")

        with ui.dialog() as move_dialog, ui.card().classes("w-full max-w-2xl"):
            ui.label("Test-Mail ins Training verschieben?").classes("text-h6")
            move_dialog_label = ui.label()
            ui.label(
                "Die Mail wird aus dem Testdatensatz entfernt und unter ihrer "
                "tatsächlichen Klasse in den Trainingsdatensatz verschoben."
            ).classes("text-body2")
            with ui.row().classes("w-full justify-end"):
                ui.button("Abbrechen", on_click=move_dialog.close).props("flat")
                confirm_move_button = ui.button(
                    "Verschieben",
                    icon="drive_file_move",
                    color="warning",
                )

        with ui.dialog() as relabel_dialog, ui.card().classes("w-full max-w-2xl"):
            ui.label("Label der E-Mail korrigieren").classes("text-h6")
            relabel_dialog_label = ui.label()
            target_class_select = ui.select(
                [],
                label="Neue Klasse",
            ).classes("w-full")
            ui.label(
                "Die Mail bleibt im aktuellen Datensatz. Unterordner wie Inbox "
                "oder SentItems werden beibehalten."
            ).classes("text-body2")
            with ui.row().classes("w-full justify-end"):
                ui.button("Abbrechen", on_click=relabel_dialog.close).props("flat")
                confirm_relabel_button = ui.button(
                    "Klasse ändern",
                    icon="label",
                    color="primary",
                )

        with ui.dialog() as secondary_label_dialog, ui.card().classes("w-full max-w-2xl"):
            ui.label("Optionales Zweitlabel").classes("text-h6")
            secondary_label_dialog_label = ui.label()
            secondary_label_select = ui.select(
                [],
                label="Zweitlabel",
                clearable=True,
            ).classes("w-full")
            ui.label(
                "Die E-Mail bleibt ausschließlich in ihrer Hauptklasse gespeichert. "
                "Das Zweitlabel wird im zentralen Manifest erfasst."
            ).classes("text-body2")
            with ui.row().classes("w-full justify-end"):
                ui.button("Abbrechen", on_click=secondary_label_dialog.close).props("flat")
                confirm_secondary_label_button = ui.button(
                    "Zweitlabel speichern",
                    icon="save",
                    color="secondary",
                )

    def refresh_rows() -> None:
        """Aktualisiert die Tabelle entsprechend der aktiven Filter."""
        evaluation = state["evaluation"]
        if evaluation is None:
            return
        selected_class = class_filter.value
        filtered_rows = [
            build_analysis_table_row(row, label_manifest)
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
        explorer_button.set_visibility(True)
        open_button.set_visibility(True)
        state["selected_file_path"] = row["file_path"]
        state["selected_row"] = row
        relabel_button.set_visibility(True)
        secondary_label_button.set_visibility(True)
        can_move = (
            state["evaluated_dataset_name"] == "Testdatensatz"
            and not row["correct"]
        )
        move_button.set_visibility(can_move)

    def remove_row_after_move(file_path: str) -> None:
        """Entfernt eine verschobene E-Mail ohne erneute Modell-Auswertung aus der GUI.

        Args:
            file_path: Bisheriger Dateipfad der verschobenen E-Mail.

        Returns:
            None.
        """
        evaluation = state["evaluation"]
        if evaluation is not None:
            evaluation.rows = [
                evaluation_row
                for evaluation_row in evaluation.rows
                if evaluation_row["file_path"] != file_path
            ]
        state["selected_file_path"] = None
        state["selected_row"] = None
        explorer_button.set_visibility(False)
        open_button.set_visibility(False)
        move_button.set_visibility(False)
        relabel_button.set_visibility(False)
        secondary_label_button.set_visibility(False)
        detail_text.value = ""
        refresh_rows()

    def toggle_chart(
        chart_name: str,
        selected_card: Any,
        selected_chart: Any,
        other_card: Any,
        other_chart: Any,
    ) -> None:
        """Schaltet ein Diagramm zwischen normaler und doppelter Größe um.

        Args:
            chart_name: Eindeutiger Name des ausgewählten Diagramms.
            selected_card: Angeklickte NiceGUI-Karte.
            selected_chart: Diagramm in der angeklickten Karte.
            other_card: Andere Diagrammkarte der Zeile.
            other_chart: Diagramm in der anderen Karte.

        Returns:
            None.
        """
        is_expanded = state["expanded_chart"] == chart_name
        state["expanded_chart"] = None if is_expanded else chart_name
        selected_card.classes(
            replace="w-full xl:w-[48%] cursor-pointer transition-all"
            if is_expanded
            else "w-full cursor-pointer transition-all"
        )
        other_card.classes(
            replace="w-full xl:w-[48%] cursor-pointer transition-all"
        )
        selected_chart.classes(
            replace="w-full h-[650px]"
            if is_expanded
            else "w-full h-[1300px]"
        )
        other_chart.classes(replace="w-full h-[650px]")

    def request_move() -> None:
        """Öffnet den Bestätigungsdialog für die ausgewählte Fehlklassifikation."""
        row = state["selected_row"]
        if (
            not isinstance(row, dict)
            or row.get("correct")
            or state["evaluated_dataset_name"] != "Testdatensatz"
        ):
            ui.notify("Bitte eine Fehlklassifikation aus dem Testdatensatz auswählen.", type="warning")
            return
        move_dialog_label.text = (
            f"{row['file_name']} ({row['actual_class']} → {row['predicted_class']})"
        )
        move_dialog.open()

    async def confirm_move() -> None:
        """Verschiebt die ausgewählte Test-Mail und aktualisiert anschließend die Analyse."""
        row = state["selected_row"]
        if not isinstance(row, dict):
            return
        confirm_move_button.disable()
        try:
            destination_path = await run.io_bound(
                move_test_email_to_training,
                row["file_path"],
                dataset_paths["Testdatensatz"],
                dataset_paths["Trainingsdatensatz"],
                row["actual_class"],
            )
            await run.io_bound(
                label_manifest.update_location,
                row["file_path"],
                destination_path,
                row["actual_class"],
                "train",
            )
            await run.io_bound(
                email_search_engine.relocate_indexed_email,
                row["file_path"],
                destination_path,
                row["actual_class"],
            )
            move_dialog.close()
            remove_row_after_move(row["file_path"])
            detail_label.text = f"Verschoben nach {destination_path}"
            status_label.text = (
                "Änderungen vorhanden. Kennzahlen werden spätestens in fünf "
                "Minuten oder über 'Jetzt aktualisieren' neu berechnet."
            )
            ui.notify(
                "E-Mail wurde verschoben; die nächste Mail kann sofort bearbeitet werden.",
                type="positive",
            )
        except Exception as error:
            logger.exception("Test-Mail konnte nicht ins Training verschoben werden.")
            ui.notify(str(error), type="negative", timeout=10000)
        finally:
            confirm_move_button.enable()

    def request_relabel() -> None:
        """Öffnet die Klassenauswahl für die aktuell ausgewählte E-Mail."""
        row = state["selected_row"]
        evaluation = state["evaluation"]
        if not isinstance(row, dict) or evaluation is None:
            ui.notify("Bitte zuerst eine E-Mail auswählen.", type="warning")
            return
        target_classes = sorted(
            class_name
            for class_name in evaluation.class_names
            if class_name != row["actual_class"]
        )
        if not target_classes:
            ui.notify("Es ist keine andere Zielklasse verfügbar.", type="warning")
            return
        target_class_select.options = target_classes
        target_class_select.value = (
            row["predicted_class"]
            if row["predicted_class"] in target_classes
            else target_classes[0]
        )
        target_class_select.update()
        relabel_dialog_label.text = (
            f"{row['file_name']} ist derzeit als '{row['actual_class']}' gelabelt."
        )
        relabel_dialog.open()

    def request_secondary_label() -> None:
        """Öffnet die Auswahl für ein optionales manuelles Zweitlabel.

        Returns:
            None.
        """
        row = state["selected_row"]
        evaluation = state["evaluation"]
        if not isinstance(row, dict) or evaluation is None:
            ui.notify("Bitte zuerst eine E-Mail auswählen.", type="warning")
            return
        available_secondary_labels = [
            class_name
            for class_name in sorted(evaluation.class_names)
            if class_name != row["actual_class"]
        ]
        secondary_label_select.options = available_secondary_labels
        predicted_label = row.get("predicted_class")
        existing_secondary_label = label_manifest.get_secondary_label(row["file_path"])
        secondary_label_select.value = select_initial_secondary_label(
            predicted_label,
            existing_secondary_label,
            available_secondary_labels,
        )
        secondary_label_select.update()
        secondary_label_dialog_label.text = (
            f"Hauptlabel: {row['actual_class']} · Datei: {row['file_name']}"
        )
        secondary_label_dialog.open()

    async def confirm_secondary_label() -> None:
        """Speichert oder entfernt das Zweitlabel der ausgewählten E-Mail.

        Returns:
            None.
        """
        row = state["selected_row"]
        if not isinstance(row, dict):
            return
        selected_label = secondary_label_select.value
        dataset_name = state["evaluated_dataset_name"]
        dataset_split = "train" if dataset_name == "Trainingsdatensatz" else "test"
        confirm_secondary_label_button.disable()
        try:
            await run.io_bound(
                label_manifest.set_secondary_label,
                row["file_path"],
                row["actual_class"],
                selected_label,
                "classifier_analysis_gui_nicegui",
                Path(row["file_path"]).parent.name,
                dataset_split,
            )
            secondary_label_dialog.close()
            row["secondary_label"] = selected_label or ""
            refresh_rows()
            detail_label.text = (
                f"{row['file_name']}: {row['actual_class']}"
                + (f" + {selected_label}" if selected_label else "")
                + f" → {row['predicted_class']}"
            )
            ui.notify(
                "Zweitlabel gespeichert." if selected_label else "Zweitlabel entfernt.",
                type="positive",
            )
        except Exception as error:
            logger.exception("Zweitlabel konnte nicht gespeichert werden.")
            ui.notify(str(error), type="negative", timeout=10000)
        finally:
            confirm_secondary_label_button.enable()

    async def confirm_relabel() -> None:
        """Verschiebt die ausgewählte E-Mail in die gewählte Klasse."""
        row = state["selected_row"]
        target_class = target_class_select.value
        if not isinstance(row, dict) or not isinstance(target_class, str):
            ui.notify("Bitte eine Zielklasse auswählen.", type="warning")
            return
        confirm_relabel_button.disable()
        try:
            evaluated_dataset_name = state["evaluated_dataset_name"]
            if not isinstance(evaluated_dataset_name, str):
                raise ValueError("Der ausgewertete Datensatz ist nicht mehr bekannt.")
            destination_path = await run.io_bound(
                move_email_to_class,
                row["file_path"],
                dataset_paths[evaluated_dataset_name],
                row["actual_class"],
                target_class,
            )
            await run.io_bound(
                label_manifest.update_location,
                row["file_path"],
                destination_path,
                target_class,
                "train" if evaluated_dataset_name == "Trainingsdatensatz" else "test",
            )
            await run.io_bound(
                email_search_engine.relocate_indexed_email,
                row["file_path"],
                destination_path,
                target_class,
            )
            relabel_dialog.close()
            remove_row_after_move(row["file_path"])
            detail_label.text = f"Label geändert; verschoben nach {destination_path}"
            status_label.text = (
                "Änderungen vorhanden. Kennzahlen werden spätestens in fünf "
                "Minuten oder über 'Jetzt aktualisieren' neu berechnet."
            )
            ui.notify(
                f"E-Mail wurde von '{row['actual_class']}' nach "
                f"'{target_class}' verschoben. Die nächste Mail kann sofort "
                "bearbeitet werden.",
                type="positive",
            )
        except Exception as error:
            logger.exception("Label der E-Mail konnte nicht geändert werden.")
            ui.notify(str(error), type="negative", timeout=10000)
        finally:
            confirm_relabel_button.enable()

    async def analyze(dataset_name: str | None = None) -> None:
        """Lädt Modell und einen Datensatz außerhalb des UI-Threads.

        Args:
            dataset_name: Optionaler Datensatz für eine automatische oder manuelle
                Aktualisierung. Ohne Angabe gilt die aktuelle Auswahl.

        Returns:
            None.
        """
        if state["is_analyzing"]:
            return
        state["is_analyzing"] = True
        progress.set_visibility(True)
        analyze_button.disable()
        refresh_button.disable()
        status_label.text = "Modell und E-Mails werden ausgewertet …"
        try:
            selected_dataset_name = dataset_name or dataset_select.value
            selected_path = dataset_paths[selected_dataset_name]
            dataset_kind = "train" if selected_dataset_name == "Trainingsdatensatz" else "test"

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
            state["evaluated_dataset_name"] = selected_dataset_name
            state["selected_file_path"] = None
            state["selected_row"] = None
            explorer_button.set_visibility(False)
            open_button.set_visibility(False)
            move_button.set_visibility(False)
            relabel_button.set_visibility(False)
            secondary_label_button.set_visibility(False)
            detail_label.text = "Zeile auswählen, um Details zu sehen."
            detail_text.value = ""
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
            state["expanded_chart"] = None
            with charts_container:
                class_card = ui.card().classes(
                    "w-full xl:w-[48%] cursor-pointer transition-all"
                ).tooltip("Klicken, um Breite und Höhe des Diagramms zu verdoppeln")
                with class_card:
                    ui.label("Güte je Klasse").classes("text-h6")
                    class_chart = ui.echart(
                        build_class_chart_options(evaluation)
                    ).classes("w-full h-[650px]")
                confusion_card = ui.card().classes(
                    "w-full xl:w-[48%] cursor-pointer transition-all"
                ).tooltip("Klicken, um Breite und Höhe des Diagramms zu verdoppeln")
                with confusion_card:
                    ui.label("Konfusionsmatrix").classes("text-h6")
                    confusion_chart = ui.echart(
                        build_confusion_chart_options(evaluation)
                    ).classes("w-full h-[650px]")
                class_card.on(
                    "click",
                    lambda: toggle_chart(
                        "class",
                        class_card,
                        class_chart,
                        confusion_card,
                        confusion_chart,
                    ),
                )
                confusion_card.on(
                    "click",
                    lambda: toggle_chart(
                        "confusion",
                        confusion_card,
                        confusion_chart,
                        class_card,
                        class_chart,
                    ),
                )
            class_filter.options = ["Alle Klassen"] + sorted(item["class_name"] for item in evaluation.class_metrics)
            class_filter.value = "Alle Klassen"
            class_filter.update()
            refresh_rows()
            refresh_button.set_visibility(True)
            status_label.text = f"{len(evaluation.rows)} E-Mails aus {selected_path} ausgewertet."
        except Exception as error:
            logger.exception("Datensatz konnte nicht ausgewertet werden.")
            status_label.text = f"Fehler: {error}"
            ui.notify(str(error), type="negative", timeout=10000)
        finally:
            state["is_analyzing"] = False
            progress.set_visibility(False)
            analyze_button.enable()
            refresh_button.enable()

    async def refresh_evaluation() -> None:
        """Berechnet den zuletzt ausgewerteten Datensatz erneut.

        Returns:
            None.
        """
        evaluated_dataset_name = state["evaluated_dataset_name"]
        if isinstance(evaluated_dataset_name, str):
            await analyze(evaluated_dataset_name)

    async def automatic_refresh() -> None:
        """Aktualisiert eine vorhandene Auswertung im Fünf-Minuten-Takt.

        Returns:
            None.
        """
        if state["evaluation"] is not None and not state["is_analyzing"]:
            await refresh_evaluation()

    analyze_button.on_click(lambda: analyze())
    refresh_button.on_click(refresh_evaluation)
    explorer_button.on_click(
        lambda: open_email_in_explorer(state["selected_file_path"])
        if state["selected_file_path"]
        else None
    )
    open_button.on_click(
        lambda: open_email_file(state["selected_file_path"])
        if state["selected_file_path"]
        else None
    )
    move_button.on_click(request_move)
    confirm_move_button.on_click(confirm_move)
    relabel_button.on_click(request_relabel)
    confirm_relabel_button.on_click(confirm_relabel)
    secondary_label_button.on_click(request_secondary_label)
    confirm_secondary_label_button.on_click(confirm_secondary_label)
    errors_only.on_value_change(lambda _: refresh_rows())
    class_filter.on_value_change(lambda _: refresh_rows())
    table.on("rowClick", show_row)
    ui.timer(300, automatic_refresh)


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
