"""NiceGUI-Oberfläche für den Laufzeitstatus des Watchdogs."""

import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from nicegui import app, ui

from .watcher import Watcher

logger = logging.getLogger(__name__)


class WatchdogGUI:
    """Visualisiert Queue und tatsächlich persistierte Memory-Chunks."""

    def __init__(self, watcher: Watcher) -> None:
        """Initialisiert die Oberfläche für einen Watcher.

        Args:
            watcher: Watcher, dessen Laufzeitstatus dargestellt wird.

        Returns:
            None
        """
        self.watcher = watcher
        self.current_task_label: Any = None
        self.queue_table: Any = None
        self.pdf_select: Any = None
        self.pdf_summary_label: Any = None
        self.chunk_container: Any = None
        self._known_pdf_paths: list[str] = []

    def build(self) -> None:
        """Erzeugt alle NiceGUI-Komponenten und den Aktualisierungstimer.

        Returns:
            None
        """
        ui.page_title("MCP University Watchdog")
        with ui.header().classes("items-center justify-between"):
            ui.label("MCP University Watchdog").classes("text-h5")
            ui.badge("Live", color="positive")

        with ui.column().classes("w-full max-w-screen-xl mx-auto p-4 gap-4"):
            with ui.card().classes("w-full"):
                ui.label("Aktuelle Aufgaben").classes("text-h6")
                self.current_task_label = ui.label("Keine Aufgabe aktiv").classes("text-body1 whitespace-pre-line")

            with ui.card().classes("w-full"):
                ui.label("Warteschlange").classes("text-h6")
                self.queue_table = ui.table(
                    columns=[
                        {"name": "label", "label": "Aufgabe", "field": "label", "align": "left"},
                        {"name": "path", "label": "Pfad", "field": "path", "align": "left"},
                        {
                            "name": "enqueued_at_text",
                            "label": "Vorgemerkt",
                            "field": "enqueued_at_text",
                            "align": "left",
                        },
                    ],
                    rows=[],
                    row_key="path",
                    pagination={"rowsPerPage": 0},
                ).classes("w-full")
                self.queue_table.props("flat bordered wrap-cells")

            with ui.card().classes("w-full"):
                ui.label("Persistierte Memory-Chunks dieses Watchdog-Laufs").classes("text-h6")
                ui.label(
                    "Angezeigt werden genau die Chunks, die in Qdrant und BM25 gespeichert wurden."
                ).classes("text-caption text-grey-7")
                self.pdf_select = ui.select(
                    options=[],
                    label="Memory-Datei auswählen",
                    on_change=lambda event: self._render_selected_pdf(event.value),
                ).classes("w-full")
                self.pdf_summary_label = ui.label("Noch keine Memory-Datei indexiert.")
                self.chunk_container = ui.column().classes("w-full gap-2")

        ui.timer(1.0, self.refresh)
        self.refresh()

    def refresh(self) -> None:
        """Aktualisiert die sichtbaren Komponenten aus einem Status-Snapshot.

        Returns:
            None
        """
        snapshot = self.watcher.status_snapshot()
        current_tasks = snapshot.get("current_tasks", [])
        if current_tasks:
            self.current_task_label.text = "\n".join(
                f"{task['label']}: {task['path']}" for task in current_tasks
            )
        else:
            self.current_task_label.text = "Keine Aufgabe aktiv"

        self.queue_table.rows = snapshot["pending_tasks"]
        self.queue_table.update()

        pdf_paths = sorted(snapshot["memory_files"], key=str.lower)
        if pdf_paths != self._known_pdf_paths:
            selected_path = self.pdf_select.value
            self._known_pdf_paths = pdf_paths
            self.pdf_select.options = {
                path: f"{Path(path).name} — {Path(path).parent}" for path in pdf_paths
            }
            if selected_path not in pdf_paths:
                self.pdf_select.value = pdf_paths[0] if pdf_paths else None
            self.pdf_select.update()
            self._render_selected_pdf(self.pdf_select.value)

    def _render_selected_pdf(self, pdf_path: str | None) -> None:
        """Zeigt die persistent indexierten Chunks der ausgewählten Datei an.

        Args:
            pdf_path: Vollständiger Pfad der ausgewählten PDF.

        Returns:
            None
        """
        self.chunk_container.clear()
        if not pdf_path:
            self.pdf_summary_label.text = "Noch keine Memory-Datei indexiert."
            return
        pdf_data = self.watcher.status_snapshot()["memory_files"].get(pdf_path)
        if not pdf_data:
            self.pdf_summary_label.text = "Für diese Datei ist kein Indexbericht verfügbar."
            return
        chunks = pdf_data["chunks"]
        indexed_at = datetime.fromtimestamp(pdf_data["indexed_at"]).strftime("%d.%m.%Y %H:%M:%S")
        self.pdf_summary_label.text = (
            f"Status: {pdf_data['status']} · Index: {pdf_data['index_name']} · "
            f"{len(chunks)} Chunks · {pdf_data['chunk_size']}/{pdf_data['chunk_overlap']} Tokens · "
            f"Qdrant: {pdf_data.get('qdrant_status', 'unbekannt')} · "
            f"BM25: {pdf_data.get('bm25_status', 'unbekannt')} · "
            f"{pdf_data['embedding_model']} · {indexed_at}"
        )
        with self.chunk_container:
            for chunk_number, chunk in enumerate(chunks, start=1):
                with ui.expansion(f"Chunk {chunk_number}", icon="article").classes("w-full"):
                    ui.markdown(chunk).classes("w-full whitespace-pre-wrap")


def run_watchdog_gui(
    watcher: Watcher,
    host: str = "127.0.0.1",
    port: int = 8088,
    open_browser: bool = True,
) -> None:
    """Startet Watchdog und NiceGUI im selben Prozess.

    Args:
        watcher: Konfigurierter Watcher.
        host: Bind-Adresse der lokalen Oberfläche.
        port: TCP-Port der Oberfläche.
        open_browser: Öffnet die Oberfläche automatisch im Browser.

    Returns:
        None
    """
    watchdog_thread = threading.Thread(target=watcher.start, name="mcp-watchdog", daemon=True)
    watchdog_thread.start()
    app.on_shutdown(watcher.stop)
    logger.info("Watchdog-GUI erreichbar unter http://%s:%s", host, port)
    ui.run(
        root=lambda: WatchdogGUI(watcher).build(),
        host=host,
        port=port,
        title="MCP University Watchdog",
        reload=False,
        show=open_browser,
    )
