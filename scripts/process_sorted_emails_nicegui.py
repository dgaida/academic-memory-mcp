"""NiceGUI-Oberfläche für E-Mail-Sortierung und live visualisierte Antwortprozesse."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from nicegui import app, context, run, ui

from email_classifier.controller import EmailController
from mcp_university.config import get_config
from mcp_university.utils.email_label_manifest import EmailLabelManifest
from mcp_university.utils.process_trace import ProcessTrace, load_process_traces

logger = logging.getLogger(__name__)

GRAPH_JAVASCRIPT = """
window.mailProcessNetwork = null;
window.mailProcessSelection = null;
window.renderMailProcessTrace = function(trace) {
  const container = document.getElementById('mail-process-graph');
  if (!container || !window.vis) return;
  const colors = {
    completed: {background: '#ecfdf5', border: '#16a34a'},
    running: {background: '#eff6ff', border: '#2563eb'},
    failed: {background: '#fef2f2', border: '#dc2626'},
    skipped: {background: '#f8fafc', border: '#94a3b8'},
    pending: {background: '#fffbeb', border: '#d97706'}
  };
  const fixedLevels = {
    input_mail: 0,
    profile: 1, conversation: 1, appointment: 1, final_submission: 1,
    questions: 2, appointments: 2, free_slots: 2,
    okf: 3, memory: 3, web: 3,
    llm: 4,
    mail_draft: 5,
    final_mail: 6, archive: 6, error: 6
  };
  const levelFor = node => {
    if (Object.prototype.hasOwnProperty.call(fixedLevels, node.id)) return fixedLevels[node.id];
    if ((node.id || '').startsWith('tool_')) return 5;
    return 3;
  };
  const nodes = new vis.DataSet((trace.nodes || []).map(node => ({
    id: node.id,
    label: `${node.status === 'completed' ? '✓ ' : node.status === 'failed' ? '✕ ' : ''}${node.label}`,
    title: node.label,
    color: colors[node.status] || colors.pending,
    borderWidth: node.status === 'running' ? 4 : 2,
    shape: node.category === 'model' ? 'hexagon' : node.category === 'source' ? 'database' : 'box',
    level: levelFor(node),
    font: {face: 'Inter, sans-serif', size: 15},
    margin: 14,
    shadow: true,
    raw: node
  })));
  const visibleEdges = (trace.edges || []).filter(edge =>
    !((edge.from || '').startsWith('tool_') && edge.to === 'llm')
  );
  const edges = new vis.DataSet(visibleEdges.map(edge => ({
    id: edge.id, from: edge.from, to: edge.to, label: edge.label || '', arrows: 'to',
    color: {color: edge.status === 'failed' ? '#dc2626' : '#64748b'},
    font: {align: 'middle', size: 11, background: '#ffffff'}, smooth: {type: 'cubicBezier'}, raw: edge
  })));
  if (window.mailProcessNetwork) window.mailProcessNetwork.destroy();
  window.mailProcessNetwork = new vis.Network(container, {nodes, edges}, {
    layout: {hierarchical: {enabled: true, direction: 'LR', sortMethod: 'hubsize', shakeTowards: 'roots', nodeSpacing: 135, treeSpacing: 190, levelSeparation: 220}},
    physics: false, interaction: {hover: true, navigationButtons: true, keyboard: true},
    edges: {width: 2}, nodes: {widthConstraint: {maximum: 180}}
  });
  window.mailProcessNetwork.on('click', params => {
    if (params.edges.length) window.mailProcessSelection = edges.get(params.edges[0]).raw;
    else if (params.nodes.length) window.mailProcessSelection = nodes.get(params.nodes[0]).raw;
  });
  window.mailProcessNetwork.fit({animation: false});
};
"""


def _coerce_event_payload(payload: Any, default: str = "") -> str:
    """Extrahiert Text aus verschachtelten NiceGUI-Ereignisdaten.

    Args:
        payload: String, Dictionary, Sequenz oder NiceGUI-Ereigniswert.
        default: Rückgabewert ohne auffindbaren Text.

    Returns:
        str: Extrahierter Text oder der Standardwert.
    """
    if payload is None:
        return default
    if isinstance(payload, str):
        return payload
    if isinstance(payload, (int, float, bool)):
        return str(payload)
    if isinstance(payload, dict):
        for key in ("value", "modelValue", "model-value", "inputValue", "label"):
            if key in payload:
                return _coerce_event_payload(payload.get(key), default)
        for key in ("args", "detail", "target"):
            if key in payload:
                nested_value = _coerce_event_payload(payload.get(key), default)
                if nested_value != default:
                    return nested_value
        return default
    if isinstance(payload, (list, tuple)):
        for item in payload:
            item_value = _coerce_event_payload(item, default)
            if item_value != default:
                return item_value
        return default
    payload_value = getattr(payload, "value", None)
    if payload_value is not None:
        return _coerce_event_payload(payload_value, default)
    payload_args = getattr(payload, "args", None)
    if payload_args is not None:
        return _coerce_event_payload(payload_args, default)
    return default


def _extract_event_text(event: Any, default: str = "") -> str:
    """Liest einen Auswahlwert robust aus NiceGUI-Events.

    Args:
        event: Ereignisobjekt oder direkter Auswahlwert.
        default: Rückgabewert ohne nutzbare Auswahl.

    Returns:
        str: Extrahierter Auswahltext.
    """
    if isinstance(event, str):
        return event
    value = getattr(event, "value", None)
    if value is not None:
        return _coerce_event_payload(value, default)
    args = getattr(event, "args", None)
    if args is not None:
        extracted_args = _coerce_event_payload(args, default)
        if extracted_args != default:
            return extracted_args
    sender_value = getattr(getattr(event, "sender", None), "value", None)
    if sender_value is not None:
        return _coerce_event_payload(sender_value, default)
    return _coerce_event_payload(event, default)


def request_shutdown() -> None:
    """Fährt den NiceGUI-Server kontrolliert aus der Oberfläche herunter.

    Returns:
        None
    """
    logger.info("Beenden der E-Mail-Verarbeitungsoberfläche wurde angefordert.")
    try:
        ui.notify("Die Anwendung wird beendet …", type="info")
    except Exception:
        logger.debug("Beenden-Hinweis konnte nicht angezeigt werden.", exc_info=True)
    app.shutdown()


class SortedEmailNiceGUI:
    """Verwaltet Zustand, Aktionen und Prozessgraph der NiceGUI-Anwendung."""

    def __init__(
        self,
        controller: EmailController,
        source_dir: Path,
        method: str = "transformer",
        mode: str = "combined",
        age_months: Optional[int] = None,
    ) -> None:
        """Initialisiert die Oberfläche für einen Controller.

        Args:
            controller: E-Mail-Controller mit Sortier- und Antwortlogik.
            source_dir: Zu untersuchender E-Mail-Ordner.
            method: Klassifikationsmethode.
            mode: Merkmalsextraktionsmodus.
            age_months: Altersschwelle für reine Archivierung.

        Returns:
            None
        """
        self.controller = controller
        self.source_dir = source_dir
        self.method = method
        self.mode = mode
        self.age_months = age_months
        self.available_classes = sorted(controller.class_paths)
        self.label_manifest = EmailLabelManifest()
        self.skill_action_label = "5) Nutze Skill"
        self.action_choices = list(controller.ACTION_OPTIONS) + [self.skill_action_label]
        self.overview_mails: List[Dict[str, Any]] = []
        self.detail_mails: List[Dict[str, Any]] = []
        self.selected_trace: Optional[Dict[str, Any]] = None
        self.trace_dir = get_config().data_dir / "process_traces"
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.status_label: Any = None
        self.trace_select: Any = None
        self.trace_detail: Any = None
        self.main_tabs: Any = None
        self.detail_tab: Any = None
        self.processing_all_detail_mails = False
        self.detail_action_selects: Dict[int, Any] = {}

    def build(self) -> None:
        """Baut die vollständige NiceGUI-Seite auf.

        Returns:
            None
        """
        ui.add_head_html('<script src="/process-static/vis-network.min.js"></script>')
        ui.add_body_html(f"<script>{GRAPH_JAVASCRIPT}</script>")
        ui.colors(primary="#2563eb", secondary="#0f766e", accent="#7c3aed")
        with ui.header().classes("items-center justify-between"):
            ui.label("E-Mail-Sortierung & Antwort-Debugger").classes("text-xl font-semibold")
            with ui.row().classes("items-center gap-3"):
                self.status_label = ui.label("Bereit").classes("text-sm")
                ui.button(
                    "Beenden",
                    icon="power_settings_new",
                    on_click=request_shutdown,
                ).props("color=negative outline")
        with ui.tabs().classes("w-full") as tabs:
            overview_tab = ui.tab("Übersicht & Auswahl", icon="inbox")
            detail_tab = ui.tab("Detail & Verarbeitung", icon="mail")
            graph_tab = ui.tab("Prozessgraph", icon="account_tree")
        self.detail_tab = detail_tab
        with ui.tab_panels(tabs, value=overview_tab).classes("w-full") as tab_panels:
            self.main_tabs = tab_panels
            with ui.tab_panel(overview_tab):
                with ui.row().classes("items-center"):
                    ui.button("Neu scannen", icon="refresh", on_click=self.scan)
                    ui.button("Markierte detailliert prüfen", icon="arrow_forward", on_click=self.move_selected)
                    ui.button("Verbleibende archivieren", icon="archive", on_click=self.archive_remaining).props("outline")
                self.render_overview()
            with ui.tab_panel(detail_tab):
                ui.label("Prüfen Sie Klasse, Aktion, Anhänge und Regieanweisungen.").classes("text-slate-600")
                self.render_details()
            with ui.tab_panel(graph_tab):
                self._build_graph_panel()
        ui.timer(0.2, self.scan, once=True)
        ui.timer(1.0, self.refresh_live_trace)
        ui.timer(0.5, self.show_graph_selection)

    @ui.refreshable
    def render_overview(self) -> None:
        """Rendert alle gefundenen E-Mails ohne Einträge zu verbergen.

        Returns:
            None
        """
        if not self.overview_mails:
            ui.label("Keine E-Mails zum Verarbeiten.").classes("text-slate-500 p-4")
            return
        with ui.row().classes("w-full items-start"):
            for folder, title in (("Inbox", "Posteingang"), ("SentItems", "Gesendete Elemente")):
                with ui.column().classes("w-[49%]"):
                    ui.label(title).classes("text-lg font-semibold")
                    for mail in self.overview_mails:
                        is_inbox = mail.get("folder") == "Inbox"
                        if is_inbox != (folder == "Inbox"):
                            continue
                        with ui.card().classes("w-full"):
                            with ui.row().classes("w-full items-center no-wrap"):
                                mail["selected"] = mail.get("selected", False)
                                ui.checkbox(
                                    f"{mail.get('lastname', 'Unbekannt')} ({mail.get('class', 'Other')})",
                                    value=mail["selected"],
                                    on_change=lambda event, item=mail: item.update(selected=event.value),
                                ).classes("grow")
                                ui.checkbox(
                                    "Anhang speichern",
                                    value=mail.get("save_attachments", False),
                                    on_change=lambda event, item=mail: item.update(save_attachments=event.value),
                                )
                            ui.label(Path(mail["path"]).name).classes("text-xs text-slate-500")
                            with ui.row():
                                ui.button("Öffnen", icon="email", on_click=lambda item=mail: self.open_mail(item["path"])).props("flat dense")
                                ui.button("Ordner", icon="folder", on_click=lambda item=mail: self.open_folder(item["path"])).props("flat dense")

    @ui.refreshable
    def render_details(self) -> None:
        """Rendert die editierbaren Detailkarten aller ausgewählten Mails.

        Returns:
            None
        """
        self.detail_action_selects = {}
        if not self.detail_mails:
            ui.label("Keine E-Mails zur Detailansicht ausgewählt.").classes("text-slate-500 p-4")
            return
        process_all_button = ui.button(
            "Alle E-Mails im Detail-Tab verarbeiten",
            icon="playlist_play",
            on_click=self.process_all_detail_mails,
        ).classes("mb-3")
        if self.processing_all_detail_mails or not self._pending_detail_mails():
            process_all_button.disable()
        for mail in self.detail_mails:
            is_processed = mail.get("processing_status") == "completed"
            is_processing = mail.get("processing_status") == "running"
            selected_action = self._resolve_action(mail.get("selected_action")) or self._resolve_action(
                mail.get("suggested_action")
            )
            if selected_action is None:
                selected_action = self.controller.ACTION_OPTIONS[0]
            mail["selected_action"] = selected_action
            primary_label = mail.get("new_class", mail.get("class", ""))
            if "secondary_label" not in mail:
                mail["secondary_label"] = self.label_manifest.get_secondary_label(mail["path"])
            folder_label, badge_color, folder_card_classes = self._folder_visual_style(
                mail.get("folder")
            )
            card_classes = "w-full mb-3"
            if is_processed:
                card_classes += " border-2 border-green-500 bg-green-50"
            elif folder_card_classes:
                card_classes += f" {folder_card_classes}"
            with ui.card().classes(card_classes):
                with ui.row().classes("items-center gap-2"):
                    ui.badge(folder_label, color=badge_color).classes(
                        "text-xs font-semibold px-2 py-1"
                    )
                    if is_processed:
                        ui.badge("Verarbeitet", color="positive").props("outline")
                ui.label(f"{mail.get('lastname')} · {Path(mail['path']).name}").classes("text-lg font-semibold")
                ui.label(mail.get("summary", "Wird verarbeitet …")).classes("whitespace-pre-wrap")
                ui.markdown(mail.get("similarity_info", ""))
                with ui.row().classes("w-full items-start"):
                    ui.select(
                        self.available_classes,
                        value=primary_label,
                        label="Korrektes Ziel",
                        on_change=lambda event, item=mail: self._update_primary_label(event, item),
                    ).classes("min-w-64")
                    ui.select(
                        [None]
                        + [
                            class_name
                            for class_name in self.available_classes
                            if class_name != primary_label
                        ],
                        value=mail.get("secondary_label"),
                        label="Optionales Zweitlabel",
                        clearable=True,
                        on_change=lambda event, item=mail: item.update(
                            secondary_label=event.value
                        ),
                    ).classes("min-w-64")
                    action_select = ui.select(
                        self.action_choices,
                        value=selected_action,
                        label="Aktion",
                    ).classes("min-w-80")
                    self.detail_action_selects[id(mail)] = action_select
                    ui.checkbox(
                        "Anhang speichern",
                        value=mail.get("save_attachments", False),
                        on_change=lambda event, item=mail: item.update(save_attachments=event.value),
                    )
                with ui.column().classes("w-full") as instruction_container:
                    ui.textarea(
                        "Hinweise / Regieanweisungen",
                        value=mail.get("instructions", ""),
                        on_change=lambda event, item=mail: item.update(instructions=event.value),
                    ).props("outlined autogrow").classes("w-full")
                with ui.column().classes("w-full") as skill_container:
                    ui.select(
                        ["Labor-Schließberechtigung"],
                        value=mail.get("selected_skill", "Labor-Schließberechtigung"),
                        label="Skill",
                        on_change=lambda event, item=mail: item.update(selected_skill=event.value),
                    ).classes("min-w-80")
                instruction_container.set_visibility(str(selected_action).startswith("1)"))
                skill_container.set_visibility(selected_action == self.skill_action_label)
                action_select.on_value_change(
                    lambda event, item=mail, instructions=instruction_container, skills=skill_container: self._update_action_fields(
                        event,
                        item,
                        instructions,
                        skills,
                    ),
                )
                with ui.row():
                    ui.button("E-Mail öffnen", icon="email", on_click=lambda item=mail: self.open_mail(item["path"])).props("flat")
                    process_button = ui.button(
                        "Antwortprozess starten",
                        icon="play_arrow",
                        on_click=lambda item=mail: self.process_mail(item),
                    )
                    if is_processed or is_processing:
                        process_button.disable()

    @staticmethod
    def _folder_visual_style(folder: Optional[str]) -> tuple[str, str, str]:
        """Liefert Tag-Text, Badge-Farbe und Kartenklassen für den Mail-Ordner.

        Args:
            folder: Herkunftsordner der E-Mail (z. B. ``Inbox`` oder ``SentItems``).

        Returns:
            tuple[str, str, str]: ``(label, badge_color, card_classes)``.
        """
        if folder == "Inbox":
            return ("Inbox", "blue-7", "border-l-4 border-l-blue-500")
        if folder == "SentItems":
            return ("SentItems", "amber-9", "border-l-4 border-l-amber-500 bg-amber-50/40")
        label = str(folder) if folder else "Unbekannt"
        return (label, "grey-6", "border-l-4 border-l-slate-300")

    def _pending_detail_mails(self) -> List[Dict[str, Any]]:
        """Gibt noch nicht erfolgreich verarbeitete Detail-Mails zurück.

        Returns:
            List[Dict[str, Any]]: Erneut oder erstmals ausführbare E-Mails.
        """
        return [
            mail
            for mail in self.detail_mails
            if mail.get("processing_status") != "completed"
        ]

    def _synchronize_detail_actions(self) -> None:
        """Übernimmt sichtbare Aktionswerte vor einer Stapelverarbeitung.

        NiceGUI übermittelt Auswahländerungen und Schaltflächenklicks als getrennte
        Ereignisse. Daher werden die aktuellen Werte der sichtbaren Auswahlfelder vor
        dem Neurendern zusätzlich direkt in den Mail-Zustand übernommen.

        Returns:
            None
        """
        for mail in self._pending_detail_mails():
            action_select = self.detail_action_selects.get(id(mail))
            if action_select is None:
                continue
            selected_action = self._resolve_action(action_select.value)
            if selected_action is None:
                logger.warning(
                    "Sichtbare Aktionsauswahl ist ungültig und wird nicht übernommen: %r",
                    action_select.value,
                )
                continue
            mail["selected_action"] = selected_action

    def _update_primary_label(self, event: Any, mail: Dict[str, Any]) -> None:
        """Übernimmt eine Hauptklasse und verhindert identische Zweitlabels.

        Args:
            event: NiceGUI-Auswahlereignis.
            mail: Veränderbarer Mail-Zustand.

        Returns:
            None.
        """
        new_class = _extract_event_text(event).strip()
        mail["new_class"] = new_class
        if mail.get("secondary_label") == new_class:
            mail["secondary_label"] = None
            ui.notify(
                "Das Zweitlabel wurde entfernt, weil es der Hauptklasse entspricht.",
                type="warning",
            )

    def _build_graph_panel(self) -> None:
        """Erstellt Trace-Auswahl, interaktiven Graph und Payload-Inspektor."""
        with ui.row().classes("w-full items-center"):
            self.trace_select = ui.select({}, label="Aktueller oder früherer Lauf", on_change=self.select_trace).classes("grow")
            ui.button("Läufe aktualisieren", icon="refresh", on_click=self.refresh_trace_list).props("outline")
        ui.html('<div id="mail-process-graph" style="height:62vh;width:100%;border:1px solid #cbd5e1;border-radius:8px;background:#fff"></div>').classes("w-full")
        with ui.expansion("Daten des gewählten Knotens / der gewählten Kante", icon="data_object", value=True).classes("w-full"):
            self.trace_detail = ui.code("Klicken Sie auf einen Knoten oder eine Kante.", language="json").classes("w-full max-h-80 overflow-auto")
        self.refresh_trace_list()

    def _update_action_fields(
        self,
        event: Any,
        mail: Dict[str, Any],
        instruction_container: Any,
        skill_container: Any,
    ) -> None:
        """Schaltet aktionsabhängige Eingabefelder einer Detailkarte um.

        Args:
            event: NiceGUI-Ereignis der Aktionsauswahl.
            mail: Veränderbares Zustandsobjekt der E-Mail.
            instruction_container: Container der Regieanweisungen.
            skill_container: Container der Skill-Auswahl.

        Returns:
            None
        """
        action = _extract_event_text(event, mail.get("selected_action", "")).strip()
        resolved_action = self._resolve_action(action)
        if resolved_action is None:
            logger.warning("Ungültige Aktionsauswahl wird ignoriert: %r", action)
            return
        action = resolved_action
        mail["selected_action"] = action
        instruction_container.set_visibility(str(action).startswith("1)"))
        skill_container.set_visibility(action == self.skill_action_label)

    def _resolve_action(self, action: Any) -> Optional[str]:
        """Löst sichtbare, ältere oder strukturierte Aktionswerte kanonisch auf.

        Args:
            action: Rohwert aus GUI- oder Mail-Zustand.

        Returns:
            Optional[str]: Kanonische GUI-Aktion oder ``None`` bei ungültigem Wert.
        """
        action_text = _coerce_event_payload(action).strip()
        if not action_text:
            return None
        if action_text in self.action_choices:
            return action_text
        if action_text == "Nutze Skill":
            return self.skill_action_label
        number_match = re.match(r"^(\d+)\)", action_text)
        if number_match:
            number_prefix = f"{number_match.group(1)})"
            return next(
                (choice for choice in self.action_choices if choice.startswith(number_prefix)),
                None,
            )
        return None

    def _selected_action(self, mail: Dict[str, Any]) -> str:
        """Ermittelt eine ausführbare Aktion mit kontrolliertem Fallback.

        Args:
            mail: Mail-Zustand aus der Detailansicht.

        Returns:
            str: Kanonische, sicher ausführbare Aktion.

        Raises:
            ValueError: Wenn weder Auswahl noch Vorschlag auflösbar sind.
        """
        selected_value = mail.get("selected_action")
        selected_action = self._resolve_action(selected_value)
        if selected_action is not None:
            return selected_action
        suggested_value = mail.get("suggested_action")
        suggested_action = self._resolve_action(suggested_value)
        if suggested_action is not None:
            logger.warning(
                "Ungültige Aktionsauswahl %r; verwende Vorschlag %r.",
                selected_value,
                suggested_action,
            )
            mail["selected_action"] = suggested_action
            return suggested_action
        raise ValueError(
            f"Ungültige Aktionsauswahl: {selected_value!r}. "
            "Bitte wählen Sie die Aktion erneut aus."
        )

    async def scan(self) -> None:
        """Scannt den Quellordner ohne Dateiveränderungen."""
        self._status("Scanne E-Mails …")
        try:
            self.overview_mails = await run.io_bound(
                self.controller.run_sort,
                str(self.source_dir),
                self.method,
                self.mode,
                True,
            )
            self.detail_mails = []
            self.render_overview.refresh()
            self.render_details.refresh()
            self._status(f"{len(self.overview_mails)} E-Mails gefunden")
        except Exception as exc:
            logger.exception("Fehler beim Scannen der E-Mails")
            self._status(f"Fehler: {exc}", negative=True)

    async def move_selected(self) -> None:
        """Verschiebt ausgewählte vorhandene E-Mails in die Detailansicht."""
        selected = [mail for mail in self.overview_mails if mail.get("selected")]
        if not selected:
            self._status("Keine E-Mail ausgewählt", negative=True)
            return
        moved_mails = []
        missing_mails = []
        for mail in selected:
            if not Path(mail["path"]).exists():
                logger.warning("Ausgewählte E-Mail fehlt: %s", mail["path"])
                missing_mails.append(mail)
                continue
            mail["summary"] = "Wird verarbeitet …"
            mail["similarity_info"] = "Suche ähnliche E-Mails …"
            mail["selected"] = False
            moved_mails.append(mail)

        moved_ids = {id(mail) for mail in moved_mails}
        missing_ids = {id(mail) for mail in missing_mails}
        self.overview_mails = [
            mail
            for mail in self.overview_mails
            if id(mail) not in moved_ids and id(mail) not in missing_ids
        ]
        self.detail_mails.extend(moved_mails)
        self.render_overview.refresh()
        self.render_details.refresh()
        if self.main_tabs is not None and self.detail_tab is not None:
            self.main_tabs.set_value(self.detail_tab)
        self._status(f"{len(moved_mails)} E-Mail(s) in die Detailansicht verschoben")

        for mail in moved_mails:
            await self._prepare_mail(mail)
            self.render_details.refresh()

    async def _prepare_mail(self, mail: Dict[str, Any]) -> None:
        """Erzeugt Zusammenfassung, Ähnlichkeiten und Aktionsvorschlag."""
        mail_path = Path(mail["path"])
        try:
            mail["summary"] = await run.io_bound(self.controller.generate_short_summary, mail_path)
            mail["similarity_info"] = await run.io_bound(self.controller.get_similarity_info, mail_path, mail["lastname"])
            action_index = await run.io_bound(self.controller.get_suggested_action, mail_path, mail, self.age_months)
            mail["suggested_action"] = self.controller.ACTION_OPTIONS[action_index]
            mail["selected_action"] = mail["suggested_action"]
        except Exception as exc:
            logger.exception("Vorverarbeitung fehlgeschlagen: %s", mail_path)
            mail["summary"] = f"Fehler bei Verarbeitung: {exc}"
            mail["similarity_info"] = ""
            mail["suggested_action"] = self.controller.ACTION_OPTIONS[1]

    async def process_mail(self, mail: Dict[str, Any], client: Any = None) -> None:
        """Archiviert eine E-Mail und führt ihre Aktion mit Live-Trace aus.

        Args:
            mail: Zustand und Metadaten der zu verarbeitenden E-Mail.
            client: Vor einem Refresh gesicherter NiceGUI-Client.

        Returns:
            None
        """
        client = client or self._current_client()
        if mail.get("processing_status") in {"running", "completed"}:
            logger.info(
                "Bereits gestartete oder abgeschlossene E-Mail wird übersprungen: %s",
                mail.get("path"),
            )
            return
        original_path = Path(mail["path"])
        primary_label = mail.get("new_class", mail.get("class"))
        secondary_label = mail.get("secondary_label")
        if secondary_label and secondary_label == primary_label:
            self._status(
                "Haupt- und Zweitlabel müssen unterschiedlich sein.",
                negative=True,
                client=client,
            )
            return
        try:
            selected_action = self._selected_action(mail)
        except ValueError as exc:
            logger.warning("E-Mail wird vor dem Verschieben nicht verarbeitet: %s", exc)
            self._status(str(exc), negative=True, client=client)
            return
        trace = ProcessTrace(self.trace_dir, original_path, mail)
        self.controller.set_process_trace(trace)
        self.selected_trace = trace.snapshot()
        self.refresh_trace_list(trace.trace_id)
        self._render_graph(self.selected_trace, client=client)
        mail["processing_status"] = "running"
        self.render_details.refresh()
        self._status(f"Verarbeite {mail.get('lastname')} …", client=client)
        try:
            change = dict(mail)
            change["new_class"] = mail.get("new_class", mail.get("class"))
            errors = await run.io_bound(self.controller.relocate_emails, [change])
            if errors:
                raise RuntimeError("; ".join(errors))
            current_path = Path(change.get("new_path") or original_path)
            mail.update(change)
            mail["path"] = str(current_path)
            logger.info("Aktueller E-Mail-Pfad nach Archivierung: %s", current_path)
            await run.io_bound(
                self.label_manifest.set_secondary_label,
                current_path,
                change["new_class"],
                secondary_label,
                "process_sorted_emails_nicegui",
                mail.get("folder"),
                None,
            )
            if selected_action == self.skill_action_label:
                result = await run.io_bound(
                    self.controller.execute_mail_skill,
                    mail.get("selected_skill", "Labor-Schließberechtigung"),
                    current_path,
                    mail,
                )
            else:
                action_index = self.controller.ACTION_OPTIONS.index(selected_action)
                result = await run.io_bound(
                    self.controller.execute_action,
                    action_index,
                    current_path,
                    mail,
                    mail.get("instructions"),
                )
            trace.finish("completed", result)
            mail["processing_status"] = "completed"
            self._status(f"{mail.get('lastname')}: {result}", client=client)
        except Exception as exc:
            logger.exception("Antwortprozess fehlgeschlagen: %s", original_path)
            mail["processing_status"] = "failed"
            trace.node("error", "Fehler", "failed", str(exc), "error")
            trace.finish("failed", str(exc))
            self._status(f"Fehler: {exc}", negative=True, client=client)
        finally:
            self.selected_trace = trace.snapshot()
            self.controller.set_process_trace(None)
            self._render_graph(self.selected_trace, client=client)
            self.refresh_trace_list(trace.trace_id)
            self.render_details.refresh()

    async def process_all_detail_mails(self) -> None:
        """Verarbeitet alle im Detail-Tab sichtbaren E-Mails nacheinander.

        Returns:
            None
        """
        if self.processing_all_detail_mails:
            return
        client = self._current_client()
        self._synchronize_detail_actions()
        self.processing_all_detail_mails = True
        self.render_details.refresh()
        try:
            for mail in list(self._pending_detail_mails()):
                await self.process_mail(mail, client=client)
        finally:
            self.processing_all_detail_mails = False
            self.render_details.refresh()

    async def archive_remaining(self) -> None:
        """Archiviert alle vorhandenen E-Mails der Übersicht."""
        changes = []
        detail_paths = {
            str(Path(mail["path"]).resolve()).lower()
            for mail in self.detail_mails
        }
        for mail in self.overview_mails:
            resolved_path = str(Path(mail["path"]).resolve()).lower()
            if resolved_path in detail_paths:
                logger.warning(
                    "Für die Detailansicht reservierte E-Mail wird nicht archiviert: %s",
                    mail["path"],
                )
                continue
            if Path(mail["path"]).exists():
                change = dict(mail)
                change["new_class"] = mail["class"]
                changes.append(change)
            else:
                logger.warning("Zu archivierender E-Mail-Pfad fehlt: %s", mail["path"])
        errors = await run.io_bound(self.controller.relocate_emails, changes) if changes else []
        successful_paths = {str(change["path"]) for change in changes if change.get("new_path")}
        self.overview_mails = [mail for mail in self.overview_mails if str(mail["path"]) not in successful_paths]
        self.render_overview.refresh()
        self._status("Archivierung abgeschlossen" if not errors else "; ".join(errors), bool(errors))

    def refresh_trace_list(self, selected_id: Optional[str] = None) -> None:
        """Aktualisiert die Auswahl gespeicherter Antwortläufe."""
        if self.trace_select is None:
            return
        traces = load_process_traces(self.trace_dir)
        options = {
            trace["trace_id"]: f"{trace.get('started_at', '')[:19]} · {trace.get('mail_name', 'E-Mail')} · {trace.get('status', '')}"
            for trace in traces
        }
        self.trace_select.options = options
        if selected_id in options:
            self.trace_select.value = selected_id
        self.trace_select.update()

    def select_trace(self, event: Any) -> None:
        """Lädt einen früheren Lauf in den Prozessgraphen."""
        trace_id = event.value
        trace_path = self.trace_dir / f"{trace_id}.json"
        if not trace_path.exists():
            return
        self.selected_trace = json.loads(trace_path.read_text(encoding="utf-8"))
        self._render_graph(self.selected_trace)

    def refresh_live_trace(self) -> None:
        """Liest den gewählten Lauf erneut und aktualisiert den Graph in Echtzeit."""
        if not self.selected_trace:
            return
        trace_path = self.trace_dir / f"{self.selected_trace['trace_id']}.json"
        if trace_path.exists():
            try:
                refreshed = json.loads(trace_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return
            if refreshed.get("updated_at") != self.selected_trace.get("updated_at"):
                self.selected_trace = refreshed
                self._render_graph(refreshed)

    async def show_graph_selection(self) -> None:
        """Übernimmt die letzte Graphauswahl in den Payload-Inspektor."""
        if self.trace_detail is None:
            return
        try:
            selected = await ui.run_javascript("window.mailProcessSelection", timeout=1.0)
        except Exception:
            return
        if selected:
            self.trace_detail.set_content(json.dumps(selected, ensure_ascii=False, indent=2))
            await ui.run_javascript("window.mailProcessSelection = null")

    @staticmethod
    def _current_client() -> Any:
        """Liefert den aktiven NiceGUI-Client, sofern der UI-Kontext gültig ist.

        Returns:
            Any: Aktiver NiceGUI-Client oder ``None`` außerhalb eines UI-Kontexts.
        """
        try:
            return context.client
        except RuntimeError:
            logger.debug("NiceGUI-Client konnte nicht aus dem Kontext gelesen werden.", exc_info=True)
            return None

    def _render_graph(self, trace: Dict[str, Any], client: Any = None) -> None:
        """Sendet einen Trace sicher an die vis-network-Komponente.

        Args:
            trace: Zu visualisierender Prozess-Trace.
            client: Vor einem Refresh gesicherter NiceGUI-Client.

        Returns:
            None
        """
        payload = json.dumps(trace, ensure_ascii=False).replace("</", "<\\/")
        try:
            if client is None:
                ui.run_javascript(f"window.renderMailProcessTrace({payload})")
            else:
                client.run_javascript(f"window.renderMailProcessTrace({payload})")
        except RuntimeError:
            logger.debug("Prozessgraph konnte nicht aktualisiert werden.", exc_info=True)

    def _status(
        self,
        message: str,
        negative: bool = False,
        client: Any = None,
    ) -> None:
        """Setzt Kopfzeilenstatus und zeigt eine Benachrichtigung.

        Args:
            message: Anzuzeigender Statustext.
            negative: Kennzeichnet eine Fehlermeldung.
            client: Vor einem Refresh gesicherter NiceGUI-Client.

        Returns:
            None
        """
        logger.warning(message) if negative else logger.info(message)
        if self.status_label is not None:
            self.status_label.set_text(message)
        try:
            if client is None:
                ui.notify(message, type="negative" if negative else "info")
            else:
                with client:
                    ui.notify(message, type="negative" if negative else "info")
        except RuntimeError:
            logger.debug("Statusbenachrichtigung konnte nicht angezeigt werden.", exc_info=True)

    @staticmethod
    def open_mail(path: Any) -> None:
        """Öffnet eine Mail im registrierten Desktopprogramm."""
        try:
            os.startfile(str(path))
        except OSError as exc:
            ui.notify(f"E-Mail konnte nicht geöffnet werden: {exc}", type="negative")

    @staticmethod
    def open_folder(path: Any) -> None:
        """Öffnet den Dateiordner im Explorer."""
        try:
            subprocess.run(["explorer", "/select,", str(path)], check=False)
        except OSError as exc:
            ui.notify(f"Ordner konnte nicht geöffnet werden: {exc}", type="negative")


def run_nicegui_gui(
    controller: EmailController,
    source_dir: Path,
    method: str = "transformer",
    mode: str = "combined",
    age_months: Optional[int] = None,
    port: int = 8084,
    native: bool = False,
    reload: bool = False,
) -> None:
    """Startet die E-Mail-Verarbeitung als NiceGUI-Anwendung.

    Args:
        controller: Konfigurierter E-Mail-Controller.
        source_dir: Ordner mit neu sortierten E-Mails.
        method: Klassifikationsmethode.
        mode: Merkmalsextraktionsmodus.
        age_months: Altersschwelle für Archivierungsvorschläge.
        port: Lokaler HTTP-Port.
        native: Start als Desktopfenster.
        reload: Aktiviert NiceGUI-Autoreload.

    Returns:
        None
    """
    static_path = Path(__file__).resolve().parents[1] / "lib" / "vis-9.1.2"
    app.add_static_files("/process-static", str(static_path))
    application = SortedEmailNiceGUI(controller, source_dir, method, mode, age_months)

    @ui.page("/")
    def index() -> None:
        """Erzeugt die Hauptseite für jeden verbundenen Client."""
        application.build()

    try:
        ui.run(
            title="E-Mail-Sortierung & Antwort-Debugger",
            host="127.0.0.1",
            port=port,
            native=native,
            reload=reload,
            show=True,
        )
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("NiceGUI-Oberfläche wurde durch Benutzerabbruch beendet.")
    finally:
        logger.info("NiceGUI-Oberfläche wurde beendet.")
