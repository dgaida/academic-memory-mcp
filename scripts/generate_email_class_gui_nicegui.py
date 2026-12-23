"""NiceGUI zum Erzeugen synthetischer Outlook-E-Mails für eine E-Mail-Klasse."""

import argparse
import asyncio
import logging
from pathlib import Path

import yaml
from nicegui import run, ui

from mcp_university.config import get_config
from mcp_university.utils.synthetic_email_generator import (
    SyntheticEmailGenerator,
    default_documents_directory,
)

logger = logging.getLogger("generate_email_class_gui_nicegui")


def load_email_classes(config_directory: Path) -> list[str]:
    """Lädt die Klassennamen aus der Klassifikator-Pfadkonfiguration.

    Die Schlüssel unter ``class_paths`` in ``classifier_paths.yaml`` werden
    als E-Mail-Klassen interpretiert.

    Args:
        config_directory: Verzeichnis mit den Konfigurationsdateien.

    Returns:
        list[str]: Alphabetisch sortierte, eindeutige Klassennamen.

    Raises:
        FileNotFoundError: Wenn ``classifier_paths.yaml`` nicht existiert.
        ValueError: Wenn ``class_paths`` nicht als Zuordnung vorliegt oder leer ist.
    """
    yaml_path = config_directory / "classifier_paths.yaml"
    if not yaml_path.exists():
        raise FileNotFoundError(f"Konfigurationsdatei nicht gefunden: {yaml_path}")
    with yaml_path.open("r", encoding="utf-8") as config_file:
        config_data = yaml.safe_load(config_file)
    class_paths = config_data.get("class_paths") if isinstance(config_data, dict) else None
    if not isinstance(class_paths, dict) or not class_paths:
        raise ValueError(f"{yaml_path} enthält keine gültigen class_paths.")
    return sorted({str(class_name).strip() for class_name in class_paths if str(class_name).strip()}, key=str.casefold)


def choose_directory(current_directory: str) -> str:
    """Öffnet den nativen Windows-Dialog zur Auswahl des Ausgabeordners.

    Args:
        current_directory: Aktuell eingetragener Ausgabeordner.

    Returns:
        str: Ausgewählter oder unverändert aktueller Pfad.
    """
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    try:
        selected_directory = filedialog.askdirectory(
            initialdir=current_directory or str(default_documents_directory()),
            title="Ausgabeordner auswählen",
        )
        return selected_directory or current_directory
    finally:
        root.destroy()


class SyntheticEmailGUI:
    """NiceGUI-Oberfläche für die synthetische E-Mail-Erzeugung."""

    def __init__(self, generator: SyntheticEmailGenerator | None = None) -> None:
        """Initialisiert die Oberfläche und ihren Generator.

        Args:
            generator: Optionaler Generator für Tests und Sonderkonfigurationen.

        Returns:
            None
        """
        self.generator = generator or SyntheticEmailGenerator()
        self.output_directory = None
        self.result_list = None
        self.generate_button = None

    def build_ui(self) -> None:
        """Baut alle Eingabefelder und Aktionen der NiceGUI-Seite auf.

        Returns:
            None
        """
        config = get_config()
        email_classes = load_email_classes(config.config_dir)
        ui.page_title("Synthetische E-Mail-Klassen")
        with ui.column().classes("w-full max-w-4xl mx-auto p-6 gap-4"):
            ui.label("Synthetische E-Mails erzeugen").classes("text-2xl font-bold")
            ui.label(
                f"Modell: {config.okf.provider} / {config.okf.model}. "
                "Personenangaben werden vor Cloud-Aufrufen lokal anonymisiert."
            ).classes("text-sm text-gray-600")
            with ui.card().classes("w-full p-5 gap-3"):
                email_class = ui.select(
                    options=email_classes,
                    label="E-Mail-Klasse *",
                    with_input=True,
                ).props("clearable").classes("w-full")
                topic = ui.textarea(
                    "Thema *",
                    placeholder="z. B. Rückfrage zur Abgabe des Projektberichts",
                ).props("autogrow").classes("w-full")
                with ui.row().classes("w-full gap-4"):
                    student_name = ui.input("Name Student/in *", placeholder="Max Mustermann").classes("grow")
                    student_email = ui.input(
                        "E-Mail Student/in *",
                        placeholder="max.mustermann@smail.th-koeln.de",
                    ).classes("grow")
                count = ui.number("k (je Richtung)", value=1, min=1, max=5, step=1).classes("w-48")
                with ui.row().classes("items-center gap-6"):
                    inbox = ui.checkbox("Posteingang (Student/in → ich)", value=True)
                    sent_items = ui.checkbox("SentItems (ich → Student/in)", value=False)
                with ui.row().classes("w-full items-end gap-2"):
                    self.output_directory = ui.input(
                        "Basis-Ausgabeordner",
                        value=str(default_documents_directory()),
                    ).classes("grow")

                    async def select_directory() -> None:
                        """Wählt den Ausgabeordner ohne Blockierung des UI-Threads.

                        Returns:
                            None
                        """
                        selected = await run.io_bound(
                            choose_directory,
                            str(self.output_directory.value or ""),
                        )
                        self.output_directory.value = selected

                    ui.button("Ordner auswählen", icon="folder_open", on_click=select_directory).props("outline")

                async def generate() -> None:
                    """Validiert die GUI-Werte und startet die Erzeugung im Worker-Thread.

                    Returns:
                        None
                    """
                    directions = []
                    if inbox.value:
                        directions.append("Inbox")
                    if sent_items.value:
                        directions.append("SentItems")
                    self.generate_button.disable()
                    self.result_list.clear()
                    ui.notify("E-Mails werden erzeugt …", type="info", timeout=0, close_button=True)
                    try:
                        saved_paths = await run.io_bound(
                            self.generator.generate_and_save,
                            str(email_class.value or ""),
                            str(topic.value or ""),
                            str(student_name.value or ""),
                            str(student_email.value or ""),
                            int(count.value or 0),
                            directions,
                            Path(str(self.output_directory.value or "")),
                        )
                        with self.result_list:
                            ui.label(f"{len(saved_paths)} MSG-Datei(en) gespeichert:").classes("font-semibold")
                            for saved_path in saved_paths:
                                ui.label(str(saved_path)).classes("text-sm break-all")
                        ui.notify(f"{len(saved_paths)} E-Mail(s) erfolgreich gespeichert.", type="positive")
                    except Exception as exc:
                        logger.exception("Synthetische E-Mails konnten nicht erzeugt werden.")
                        ui.notify(str(exc), type="negative", close_button=True)
                    finally:
                        self.generate_button.enable()

                self.generate_button = ui.button(
                    "E-Mails erzeugen",
                    icon="auto_awesome",
                    on_click=generate,
                ).props("color=primary")
            self.result_list = ui.column().classes("w-full gap-1")


def main() -> None:
    """Startet die NiceGUI-Anwendung mit optionalem Desktop-Modus.

    Returns:
        None
    """
    parser = argparse.ArgumentParser(description="Synthetische E-Mail-Klassen mit NiceGUI erzeugen")
    parser.add_argument("--native", action="store_true", help="Als natives Desktop-Fenster starten")
    parser.add_argument("--port", type=int, default=8082, help="NiceGUI-Port (Standard: 8082)")
    parser.add_argument("--no-reload", action="store_true", help="Automatisches Neuladen deaktivieren")
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    SyntheticEmailGUI().build_ui()
    try:
        ui.run(
            title="Synthetische E-Mail-Klassen",
            native=arguments.native,
            port=arguments.port,
            reload=not arguments.no_reload,
            window_size=(1000, 800) if arguments.native else None,
        )
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("GUI wurde beendet.")


if __name__ in {"__main__", "__mp_main__"}:
    main()
