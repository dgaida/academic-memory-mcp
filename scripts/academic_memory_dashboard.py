"""Zentrale NiceGUI für Termine, Aufgaben, Nachrichten, Cluster und E-Mail-Workflow."""

from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from datetime import date, datetime, timedelta
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Optional

from nicegui import app, run, ui

from mcp_university.config import get_config
from mcp_university.gui.dashboard_services import (
    DashboardTask,
    EmailAddressStore,
    SummaryContextRetriever,
    build_file_tree,
    collect_dashboard_tasks,
    count_student_mails,
    get_top_tags,
    load_class_paths,
    load_email_clusters,
    run_email_workflow,
    set_task_completed,
)
from mcp_university.metadata.tag_store import EmailTagStore
from mcp_university.utils.email_tagger import default_email_tags_db_path
from mcp_university.utils.email_search import EmailSearchEngine
from mcp_university.utils.outlook import create_outlook_draft, is_outlook_open
from scripts.email_class_gui_nicegui import get_class_from_title, parse_appointments

logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[1]


class AcademicMemoryDashboard:
    """Steuert die zentrale Start- und Clusteransicht der Academic-Memory-GUI."""

    def __init__(self) -> None:
        """Initialisiert lokale Dienste und UI-Zustand.

        Returns:
            None.
        """
        self.config = get_config()
        self.student_mails_root = self.config.student_mails_dir
        self.class_paths = load_class_paths()
        self.clusters = load_email_clusters(class_paths=self.class_paths)
        self.cluster_by_name = {cluster["name"]: cluster for cluster in self.clusters}
        self.class_to_cluster = {
            email_class: cluster["name"]
            for cluster in self.clusters
            for email_class in cluster["classes"]
        }
        self.search_engine = EmailSearchEngine()
        self.address_store = EmailAddressStore()
        self.address_store.initialize_from_domains_file(self.config.student_domains_path)
        self.tag_store = EmailTagStore(default_email_tags_db_path())
        self.retriever = SummaryContextRetriever(self.class_paths)
        self.tasks: list[DashboardTask] = []
        self.appointments: list[dict[str, Any]] = []
        self.selected_cluster = ""
        self.selected_class = ""
        self.selected_tags: set[str] = set()
        self.main_container: Any = None
        self.workflow_label: Any = None
        self.workflow_button: Any = None
        self.subject_input: Any = None
        self.draft_input: Any = None
        self.draft_output: Any = None
        self.to_select: Any = None
        self.cc_select: Any = None
        self.channel_select: Any = None
        self.cluster_select: Any = None
        self.message_class_select: Any = None
        self.cluster_title: Any = None
        self.inbox_table: Any = None
        self.sent_table: Any = None
        self.task_container: Any = None
        self.appointment_container: Any = None
        self.file_tree: Any = None
        self.search_input: Any = None
        self.tag_container: Any = None
        self.class_sidebar: Any = None
        self.cluster_content: Any = None
        self.sidebar_visible = True
        self.workflow_running = False

    def build(self) -> None:
        """Baut Kopfzeile und dynamischen Hauptbereich.

        Returns:
            None.
        """
        ui.colors(primary="#1d4ed8", secondary="#0f766e", accent="#7c3aed")
        ui.add_head_html(
            """
            <style>
              body { background: #f8fafc; }
              .dashboard-card { border: 1px solid #e2e8f0; box-shadow: 0 5px 18px rgba(15,23,42,.06); }
            </style>
            """
        )
        with ui.header().classes("bg-slate-900 text-white px-6 py-3 items-center justify-between"):
            with ui.column().classes("gap-0"):
                ui.label("Academic Memory — Arbeitszentrale").classes("text-xl font-bold")
                ui.label("Termine, Aufgaben, Nachrichten, Cluster und E-Mail-Workflow").classes("text-xs text-slate-300")
            with ui.row().classes("items-center gap-3"):
                self.workflow_label = ui.label().classes("text-sm")
                ui.button(
                    "E-Mail-Suche öffnen",
                    icon="open_in_new",
                    on_click=self.start_email_search,
                ).props("outline color=white")
                self.workflow_button = ui.button(
                    "E-Mail Workflow starten", icon="play_arrow", on_click=self.start_workflow
                ).props("unelevated color=positive")
                ui.button(
                    "Beenden",
                    icon="power_settings_new",
                    on_click=self.shutdown,
                ).props("outline color=negative")
        self.main_container = ui.column().classes("w-full p-5")
        self.show_home()
        ui.timer(5, self.refresh_workflow_count)

    @staticmethod
    def shutdown() -> None:
        """Beendet den NiceGUI-Server kontrolliert.

        Returns:
            None.
        """
        logger.info("Beenden der Academic-Memory-Arbeitszentrale wurde angefordert.")
        ui.notify("Die Arbeitszentrale wird beendet …", type="info")
        app.shutdown()

    def start_email_search(self) -> None:
        """Startet die bisherige Sechs-Tab-E-Mail-Suche unabhängig im Browser.

        Returns:
            None.
        """
        command = [
            sys.executable,
            str(PROJECT_ROOT / "scripts" / "email_class_gui_nicegui.py"),
            "--legacy",
            "--no-reload",
            "--port",
            "8081",
        ]
        creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        try:
            subprocess.Popen(
                command,
                cwd=PROJECT_ROOT,
                creationflags=creation_flags,
            )
            ui.notify("E-Mail-Suche wird in einem unabhängigen Prozess geöffnet.", type="positive")
        except OSError as error:
            logger.exception("E-Mail-Suche konnte nicht gestartet werden.")
            ui.notify(f"E-Mail-Suche konnte nicht gestartet werden: {error}", type="negative")

    def refresh_workflow_count(self) -> None:
        """Aktualisiert Zähler und Aktivierungszustand des Workflow-Buttons.

        Returns:
            None.
        """
        counts = count_student_mails(self.student_mails_root)
        self.workflow_label.set_text(
            f"StudentMails: {counts['Inbox']} Inbox · {counts['SentItems']} SentItems"
        )
        if self.workflow_running or counts["total"] == 0:
            self.workflow_button.disable()
        else:
            self.workflow_button.enable()

    async def start_workflow(self) -> None:
        """Startet die drei Workflow-Schritte nicht blockierend und sequenziell.

        Returns:
            None.
        """
        self.workflow_running = True
        self.refresh_workflow_count()
        ui.notify("E-Mail-Workflow gestartet. Die Verarbeitung öffnet sich separat.", type="info")
        try:
            results = await run.io_bound(run_email_workflow, PROJECT_ROOT, self.student_mails_root)
            failed = [name for name, return_code in results if return_code != 0]
            if failed:
                ui.notify(f"Workflow beendet; Fehler bei: {', '.join(failed)}", type="warning")
            else:
                ui.notify("E-Mail-Workflow vollständig beendet.", type="positive")
        except Exception as error:
            logger.exception("E-Mail-Workflow fehlgeschlagen.")
            ui.notify(f"Workflow fehlgeschlagen: {error}", type="negative")
        finally:
            self.workflow_running = False
            self.refresh_workflow_count()

    def show_home(self) -> None:
        """Rendert Startansicht mit Wochenübersicht und Nachrichteneditor.

        Returns:
            None.
        """
        self.main_container.clear()
        self.tasks = collect_dashboard_tasks(self.class_paths)
        self.appointments = self._classified_appointments()
        with self.main_container:
            with ui.row().classes("w-full items-start gap-5 no-wrap"):
                with ui.column().classes("w-7/12 gap-4"):
                    self._build_week_overview()
                    self._build_message_composer()
                with ui.column().classes("w-5/12 gap-4"):
                    self._build_cluster_buttons()

    def _classified_appointments(self) -> list[dict[str, Any]]:
        """Lädt Termine und ergänzt das Klassifikatorlabel.

        Returns:
            list[dict[str, Any]]: Klassifizierte Termine.
        """
        class_path_strings = {name: str(path) for name, path in self.class_paths.items()}
        result = []
        now = datetime.now()
        end = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=7)
        for appointment in parse_appointments():
            appointment_date = self._parse_appointment_datetime(appointment.get("start", ""))
            if appointment_date is None or not now.replace(hour=0, minute=0, second=0, microsecond=0) <= appointment_date < end:
                continue
            email_class = get_class_from_title(appointment.get("subject", ""), class_path_strings)
            result.append({**appointment, "email_class": email_class})
        return result

    @staticmethod
    def _parse_appointment_datetime(value: str) -> Optional[datetime]:
        """Parst die in ``appointments.md`` unterstützten Datumsformate.

        Args:
            value: Datum mit optionaler Uhrzeit.

        Returns:
            Optional[datetime]: Geparster Zeitpunkt oder ``None``.
        """
        for date_format in ("%Y-%m-%d %H:%M", "%Y-%m-%d", "%d.%m.%Y %H:%M", "%d.%m.%Y"):
            try:
                return datetime.strptime(value.strip(), date_format)
            except ValueError:
                continue
        return None

    def _build_week_overview(self) -> None:
        """Baut klickbare Termin- und Aufgabenlisten.

        Returns:
            None.
        """
        with ui.card().classes("dashboard-card w-full p-4"):
            with ui.row().classes("w-full justify-between items-center"):
                ui.label("Kommende 7 Tage").classes("text-lg font-bold")
                ui.button("Aktualisieren", icon="refresh", on_click=self.show_home).props("flat dense")
            with ui.tabs().classes("w-full") as tabs:
                appointments_tab = ui.tab(f"Termine ({len(self.appointments)})", icon="event")
                tasks_tab = ui.tab(f"Aufgaben ({len(self.tasks)})", icon="task_alt")
            with ui.tab_panels(tabs, value=appointments_tab).classes("w-full"):
                with ui.tab_panel(appointments_tab).classes("p-1"):
                    if not self.appointments:
                        ui.label("Keine Termine in den kommenden sieben Tagen.").classes("text-slate-500")
                    for appointment in self.appointments:
                        with ui.button(on_click=lambda item=appointment: self.open_class_view(item["email_class"])).props(
                            "flat no-caps align=left"
                        ).classes("w-full border-b border-slate-100 py-2"):
                            with ui.row().classes("w-full items-center justify-between"):
                                with ui.column().classes("gap-0 items-start"):
                                    ui.label(appointment.get("subject", "Ohne Betreff")).classes("font-semibold")
                                    ui.label(f"{appointment.get('start', '')} · {appointment.get('participant', '')}").classes(
                                        "text-xs text-slate-500"
                                    )
                                ui.badge(appointment["email_class"], color="primary")
                with ui.tab_panel(tasks_tab).classes("p-1"):
                    if not self.tasks:
                        ui.label("Keine datierten offenen Aufgaben im Zeitfenster.").classes("text-slate-500")
                    for task in self.tasks:
                        overdue = task.deadline < date.today()
                        with ui.row().classes("w-full items-center border-b border-slate-100 py-2 no-wrap"):
                            ui.checkbox(value=False, on_change=lambda event, item=task: self.complete_task(item, event.value))
                            with ui.column().classes("gap-0 flex-grow cursor-pointer").on(
                                "click", lambda item=task: self.open_class_view(item.email_class)
                            ):
                                ui.label(task.text).classes("font-medium")
                                ui.label(f"{task.deadline.isoformat()} · {task.email_class}").classes(
                                    "text-xs text-red-700" if overdue else "text-xs text-slate-500"
                                )

    def _build_message_composer(self) -> None:
        """Baut Empfänger-Autocomplete und kontextgestützten Nachrichteneditor.

        Returns:
            None.
        """
        cluster_names = [cluster["name"] for cluster in self.clusters]
        with ui.card().classes("dashboard-card w-full p-4 gap-3"):
            ui.label("Nachricht mit lokalem Kontext ausformulieren").classes("text-lg font-bold")
            self.subject_input = ui.input(
                label="Betreff",
                placeholder="Betreff für einen Outlook-Entwurf",
            ).props("outlined").classes("w-full")
            with ui.row().classes("w-full gap-3"):
                address_options = [item["label"] for item in self.address_store.suggest("", limit=1000)]
                self.to_select = ui.select(address_options, label="An", multiple=True, with_input=True).props(
                    "use-input use-chips new-value-mode=add-unique"
                ).classes("w-1/2")
                self.cc_select = ui.select(address_options, label="CC", multiple=True, with_input=True).props(
                    "use-input use-chips new-value-mode=add-unique"
                ).classes("w-1/2")
            self.draft_input = ui.textarea(
                label="Inhalt / Stichpunkte", placeholder="Was soll mitgeteilt werden?"
            ).props("outlined autogrow").classes("w-full")
            with ui.row().classes("w-full gap-3"):
                self.channel_select = ui.select(["E-Mail", "Discord", "ILU"], value="E-Mail", label="Kanal").classes("w-1/5")
                self.cluster_select = ui.select(
                    cluster_names, label="E-Mail-Cluster", on_change=self.message_cluster_changed
                ).classes("w-2/5")
                self.message_class_select = ui.select([], label="E-Mail-Klasse (optional)", clearable=True).classes("w-2/5")
            ui.button("Entwurf erzeugen", icon="auto_awesome", on_click=self.generate_draft).classes("self-end")
            self.draft_output = ui.textarea(label="Editierbarer Entwurf").props(
                "outlined autogrow rows=10"
            ).classes("w-full min-h-64")
            ui.button(
                "In Zwischenablage kopieren",
                icon="content_copy",
                on_click=self.copy_draft,
            ).props("flat")

    async def copy_draft(self) -> None:
        """Kopiert den aktuellen Nachrichtenentwurf in die Zwischenablage.

        Returns:
            None.
        """
        await ui.run_javascript(
            f"navigator.clipboard.writeText({json.dumps(self.draft_output.value or '')})"
        )
        ui.notify("Entwurf kopiert.", type="positive")

    def message_cluster_changed(self, event: Any) -> None:
        """Filtert das optionale Klassen-Dropdown anhand des Clusters.

        Args:
            event: NiceGUI-Auswahlereignis.

        Returns:
            None.
        """
        cluster = self.cluster_by_name.get(str(event.value), {})
        self.message_class_select.options = cluster.get("classes", [])
        self.message_class_select.value = None
        self.message_class_select.update()

    async def generate_draft(self) -> None:
        """Sucht lokale Kontexte und erzeugt den Nachrichtentext.

        Returns:
            None.
        """
        request = (self.draft_input.value or "").strip()
        cluster_name = self.cluster_select.value
        if not request or not cluster_name:
            ui.notify("Bitte Nachrichtsskizze und Cluster angeben.", type="warning")
            return
        email_classes = [self.message_class_select.value] if self.message_class_select.value else self.cluster_by_name[cluster_name]["classes"]
        self.draft_output.value = "Suche lokale Kontexte und formuliere …"
        try:
            contexts = await run.io_bound(self.retriever.search, request, email_classes, 5)
            draft = await run.io_bound(
                self.retriever.draft_message,
                request,
                self.channel_select.value,
                ", ".join(self.to_select.value or []),
                ", ".join(self.cc_select.value or []),
                contexts,
            )
            self.draft_output.value = draft
            if self.channel_select.value == "E-Mail":
                await self.create_email_draft(draft)
        except Exception as error:
            logger.exception("Nachrichtenentwurf konnte nicht erzeugt werden.")
            self.draft_output.value = ""
            ui.notify(f"Entwurf fehlgeschlagen: {error}", type="negative")

    async def create_email_draft(self, draft: str) -> None:
        """Erstellt bei laufendem Outlook einen sichtbaren E-Mail-Entwurf.

        Args:
            draft: Ausformulierter Nachrichtentext.

        Returns:
            None.
        """
        if not await run.io_bound(is_outlook_open):
            ui.notify(
                "Outlook ist nicht geöffnet. Der E-Mail-Text bleibt zum Kopieren verfügbar.",
                type="warning",
            )
            return
        subject = (self.subject_input.value or "").strip() or "Neuer E-Mail-Entwurf"
        recipients = "; ".join(self.to_select.value or [])
        cc_recipients = list(self.cc_select.value or [])
        created = await run.io_bound(
            create_outlook_draft,
            subject,
            draft,
            recipients,
            cc_recipients,
        )
        if created:
            ui.notify("Der Entwurf wurde direkt in Outlook geöffnet.", type="positive")
        else:
            ui.notify(
                "Der Outlook-Entwurf konnte nicht erstellt werden; der Text bleibt erhalten.",
                type="negative",
            )

    def _build_cluster_buttons(self) -> None:
        """Baut die definierten Cluster- und zehn häufige Tag-Schaltflächen.

        Returns:
            None.
        """
        with ui.card().classes("dashboard-card w-full p-4"):
            ui.label("E-Mail-Cluster").classes("text-lg font-bold")
            with ui.grid(columns=2).classes("w-full gap-3"):
                for cluster in self.clusters:
                    ui.button(
                        cluster["name"],
                        icon="hub",
                        on_click=lambda name=cluster["name"]: self.open_cluster_view(name),
                    ).props("outline no-caps").classes("h-20")
            ui.separator().classes("my-4")
            ui.label("Häufigste Tags der letzten 6 Monate").classes("font-bold")
            tags = get_top_tags(self.tag_store, limit=10)
            with ui.row().classes("w-full gap-2"):
                for tag, count in tags:
                    ui.button(
                        f"{tag} ({count})", on_click=lambda value=tag: self.open_tag_view(value)
                    ).props("rounded outline no-caps color=secondary")
            if not tags:
                ui.label("Noch keine datierten Tag-Daten verfügbar.").classes("text-sm text-slate-500")

    def open_tag_view(self, tag: str) -> None:
        """Öffnet die Clusteransicht mit einem globalen Tagfilter.

        Args:
            tag: Ausgewähltes Tag.

        Returns:
            None.
        """
        self.selected_tags = {tag}
        self.open_cluster_view(self.clusters[0]["name"], all_classes=True)

    def open_class_view(self, email_class: str) -> None:
        """Öffnet die Detailansicht direkt für eine E-Mailklasse.

        Args:
            email_class: Zielklasse.

        Returns:
            None.
        """
        cluster_name = self.class_to_cluster.get(email_class, self.clusters[-1]["name"])
        self.open_cluster_view(cluster_name, initial_class=email_class)

    def open_cluster_view(
        self,
        cluster_name: str,
        initial_class: str = "",
        all_classes: bool = False,
    ) -> None:
        """Rendert die Cluster-/Klassenansicht mit Mails, Baum, Aufgaben und Suche.

        Args:
            cluster_name: Ausgewähltes Cluster.
            initial_class: Optional direkt auszuwählende Klasse.
            all_classes: Bei ``True`` werden alle Klassen berücksichtigt.

        Returns:
            None.
        """
        self.selected_cluster = cluster_name
        self.selected_class = initial_class
        cluster = self.cluster_by_name[cluster_name]
        self.main_container.clear()
        with self.main_container:
            with ui.row().classes("w-full items-center gap-3"):
                ui.button("Zurück", icon="arrow_back", on_click=self.show_home).props("flat")
                ui.button(
                    icon="left_panel_close",
                    on_click=self.toggle_class_sidebar,
                ).props("flat round").tooltip("E-Mail-Klassen ein-/ausblenden")
                self.cluster_title = ui.label(cluster_name).classes("text-2xl font-bold")
            with ui.row().classes("w-full items-start gap-4 no-wrap"):
                self.class_sidebar = ui.card().classes("dashboard-card w-1/5 p-3")
                with self.class_sidebar:
                    ui.label("E-Mail-Klassen").classes("font-bold")
                    ui.button(
                        "Gesamtes Cluster", on_click=lambda: self.select_cluster_class("")
                    ).props("flat no-caps align=left").classes("w-full")
                    ui.label("Einzelne Klassen anzeigen").classes(
                        "text-sm font-semibold text-slate-500 mt-2"
                    )
                    for email_class in cluster["classes"]:
                        ui.button(
                            email_class,
                            icon="label",
                            on_click=lambda value=email_class: self.select_cluster_class(value),
                        ).props("flat dense no-caps align=left").classes("w-full")
                self.cluster_content = ui.column().classes("w-4/5 gap-3")
                with self.cluster_content:
                    with ui.row().classes("w-full gap-2"):
                        self.search_input = ui.input(
                            label="In Mails und Ordnern suchen", placeholder="Suchbegriff"
                        ).props("outlined dense clearable").classes("flex-grow")
                        self.search_input.on("keydown.enter", self.refresh_cluster_content)
                        ui.button("Suchen", icon="search", on_click=self.refresh_cluster_content)
                    self.tag_container = ui.row().classes("w-full gap-2")
                    with ui.tabs().classes("w-full") as tabs:
                        mails_tab = ui.tab("E-Mails", icon="mail")
                        files_tab = ui.tab("Ordner & Dateien", icon="account_tree")
                        schedule_tab = ui.tab("Termine & Aufgaben", icon="event_note")
                    with ui.tab_panels(tabs, value=mails_tab).classes("w-full"):
                        with ui.tab_panel(mails_tab):
                            with ui.row().classes("w-full gap-4 no-wrap"):
                                self.inbox_table = self._mail_table("Inbox")
                                self.sent_table = self._mail_table("SentItems")
                        with ui.tab_panel(files_tab):
                            self.file_tree = ui.tree([], label_key="label", node_key="id").classes("w-full")
                            self.file_tree.on("dblclick", self.open_tree_item)
                        with ui.tab_panel(schedule_tab):
                            with ui.row().classes("w-full gap-4 no-wrap"):
                                self.appointment_container = ui.column().classes("w-1/2")
                                self.task_container = ui.column().classes("w-1/2")
        if all_classes:
            self.selected_cluster = ""
        self.refresh_cluster_content()

    def toggle_class_sidebar(self) -> None:
        """Klappt die gesamte Klassenleiste nach links ein oder wieder aus.

        Returns:
            None.
        """
        self.sidebar_visible = not self.sidebar_visible
        self.class_sidebar.set_visibility(self.sidebar_visible)
        if self.sidebar_visible:
            self.cluster_content.classes(remove="w-full", add="w-4/5")
        else:
            self.cluster_content.classes(remove="w-4/5", add="w-full")

    def _mail_table(self, title: str) -> Any:
        """Erstellt eine E-Mail-Tabelle einer Richtung.

        Args:
            title: Inbox oder SentItems.

        Returns:
            Any: NiceGUI-Tabelle.
        """
        with ui.column().classes("w-1/2"):
            ui.label(title).classes("font-bold")
            table = ui.table(
                columns=[
                    {"name": "date", "label": "Datum", "field": "date", "sortable": True},
                    {"name": "subject", "label": "Betreff", "field": "subject", "sortable": True},
                    {"name": "email_class", "label": "Klasse", "field": "email_class", "sortable": True},
                    {"name": "tags_text", "label": "Tags", "field": "tags_text"},
                ],
                rows=[],
                row_key="path",
                pagination={"rowsPerPage": 15},
            ).classes("w-full cursor-pointer")
            table.on("rowDblclick", lambda event: self.open_path(event.args[1].get("path", "")))
        return table

    def select_cluster_class(self, email_class: str) -> None:
        """Wechselt zwischen Cluster- und Klassenfilter.

        Args:
            email_class: Klasse oder leer für gesamtes Cluster.

        Returns:
            None.
        """
        self.selected_class = email_class
        self.selected_tags.clear()
        self.refresh_cluster_content()

    def _active_classes(self) -> set[str]:
        """Liefert die aktuell aktive Klassenmenge.

        Returns:
            set[str]: Aktive Klassen.
        """
        if self.selected_class:
            return {self.selected_class}
        if self.selected_cluster:
            return set(self.cluster_by_name[self.selected_cluster]["classes"])
        return set(self.class_paths)

    def refresh_cluster_content(self) -> None:
        """Aktualisiert E-Mails, Tags, Dateibaum, Termine und Aufgaben.

        Returns:
            None.
        """
        active_classes = self._active_classes()
        query = (self.search_input.value or "").casefold() if self.search_input else ""
        tag_by_path: dict[str, list[str]] = {}
        all_tags: Counter[str] = Counter()
        for email_class in active_classes:
            for tagged in self.tag_store.get_emails_for_class(email_class):
                tags = tagged.get("tags", [])
                tag_by_path[str(tagged.get("file_path", "")).casefold()] = tags
                all_tags.update(tags)
        self.tag_container.clear()
        with self.tag_container:
            ui.label("Top-Tags:").classes("text-sm font-semibold")
            for tag, _ in all_tags.most_common(3):
                ui.checkbox(
                    tag,
                    value=tag in self.selected_tags,
                    on_change=lambda event, value=tag: self.toggle_tag(value, event.value),
                )
        rows = []
        for item in self.search_engine.index:
            if item.get("email_class") not in active_classes:
                continue
            tags = tag_by_path.get(str(item.get("path", "")).casefold(), [])
            if self.selected_tags and not self.selected_tags.issubset(set(tags)):
                continue
            searchable = " ".join(str(item.get(key, "")) for key in ("subject", "from", "path")).casefold()
            if query and query not in searchable:
                continue
            rows.append({**item, "tags_text": ", ".join(tags)})
        rows.sort(key=lambda item: item.get("date", ""), reverse=True)
        self.inbox_table.rows = [item for item in rows if item.get("folder") == "Inbox"]
        self.sent_table.rows = [item for item in rows if item.get("folder") == "SentItems"]
        self.inbox_table.update()
        self.sent_table.update()
        roots = [self.class_paths[email_class] for email_class in active_classes if email_class in self.class_paths]
        self.file_tree._props["nodes"] = build_file_tree(roots, query=query)
        self.file_tree.update()
        self._render_cluster_schedule(active_classes)

    def toggle_tag(self, tag: str, selected: bool) -> None:
        """Ändert einen Tagfilter.

        Args:
            tag: Tagname.
            selected: Neuer Auswahlstatus.

        Returns:
            None.
        """
        if selected:
            self.selected_tags.add(tag)
        else:
            self.selected_tags.discard(tag)
        self.refresh_cluster_content()

    def _render_cluster_schedule(self, active_classes: set[str]) -> None:
        """Rendert Termine und Aufgaben des aktiven Bereichs.

        Args:
            active_classes: Aktuell ausgewählte Klassen.

        Returns:
            None.
        """
        self.appointment_container.clear()
        self.task_container.clear()
        appointments = [item for item in self._classified_appointments() if item["email_class"] in active_classes]
        tasks = [item for item in collect_dashboard_tasks(self.class_paths) if item.email_class in active_classes]
        with self.appointment_container:
            ui.label("Termine").classes("font-bold")
            for item in appointments:
                ui.label(f"{item['start']} · {item['subject']} [{item['email_class']}]").classes("text-sm")
        with self.task_container:
            ui.label("Aufgaben").classes("font-bold")
            for task in tasks:
                ui.checkbox(
                    f"{task.deadline.isoformat()} · {task.text}",
                    on_change=lambda event, item=task: self.complete_task(item, event.value),
                ).classes("text-sm")

    def complete_task(self, task: DashboardTask, completed: bool) -> None:
        """Persistiert eine abgehakte Aufgabe und aktualisiert die Ansicht.

        Args:
            task: Betroffene Aufgabe.
            completed: Gewählter Status.

        Returns:
            None.
        """
        try:
            set_task_completed(task, completed)
            ui.notify("Aufgabe als erledigt gespeichert.", type="positive")
        except (OSError, ValueError, IndexError) as error:
            ui.notify(f"Aufgabe konnte nicht gespeichert werden: {error}", type="negative")

    def open_tree_item(self, event: Any) -> None:
        """Öffnet einen im Baum doppelt bzw. erneut ausgewählten Pfad extern.

        Args:
            event: NiceGUI-Baumauswahl.

        Returns:
            None.
        """
        selected = getattr(event, "value", None) or getattr(getattr(event, "sender", None), "selected", None)
        if selected:
            self.open_path(str(selected))

    @staticmethod
    def open_path(path_value: str) -> None:
        """Öffnet Datei oder Ordner mit dem registrierten Windows-Programm.

        Args:
            path_value: Zu öffnender Pfad.

        Returns:
            None.
        """
        path = Path(path_value)
        if not path.exists():
            ui.notify(f"Pfad nicht gefunden: {path}", type="negative")
            return
        try:
            os.startfile(path)
        except OSError as error:
            ui.notify(f"Pfad konnte nicht geöffnet werden: {error}", type="negative")


def main() -> None:
    """Startet die zentrale NiceGUI-Anwendung.

    Returns:
        None.
    """
    parser = argparse.ArgumentParser(description="Academic-Memory-Arbeitszentrale")
    parser.add_argument("--port", type=int, default=8080, help="Lokaler NiceGUI-Port.")
    parser.add_argument("--native", action="store_true", help="Als Desktopfenster starten.")
    parser.add_argument("--reload", action="store_true", help="Auto-Reload aktivieren.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    application = AcademicMemoryDashboard()
    application.build()
    try:
        ui.run(
            title="Academic Memory — Arbeitszentrale",
            host="127.0.0.1",
            port=args.port,
            native=args.native,
            reload=args.reload,
            window_size=(1500, 950) if args.native else None,
        )
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Arbeitszentrale wurde beendet.")


if __name__ in {"__main__", "__mp_main__"}:
    main()
