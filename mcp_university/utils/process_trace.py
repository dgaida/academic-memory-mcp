"""Persistente Laufzeit-Traces für den grafischen E-Mail-Antwortprozess."""

from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)


def _json_value(value: Any) -> Any:
    """Konvertiert Laufzeitwerte verlustarm in JSON-kompatible Werte.

    Args:
        value: Zu konvertierender Wert.

    Returns:
        Any: JSON-kompatibler Wert.
    """
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_value(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    try:
        json.dumps(value)
        return value
    except (TypeError, ValueError):
        return str(value)


class ProcessTrace:
    """Speichert Knoten, Kanten und Payloads eines Antwortlaufs threadsicher."""

    def __init__(
        self,
        storage_dir: Path,
        mail_path: Path,
        mail_data: Optional[Dict[str, Any]] = None,
        on_change: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        """Initialisiert und persistiert einen neuen Prozess-Trace.

        Args:
            storage_dir: Zielverzeichnis für Trace-JSON-Dateien.
            mail_path: Pfad der verarbeiteten Eingangsmail.
            mail_data: Metadaten aus Klassifikation und GUI.
            on_change: Optionaler Callback nach jeder Änderung.

        Returns:
            None
        """
        now = datetime.now(ZoneInfo("Europe/Berlin"))
        self.trace_id = f"{now.strftime('%Y%m%d_%H%M%S_%f')}_{uuid.uuid4().hex[:8]}"
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.storage_dir / f"{self.trace_id}.json"
        self.on_change = on_change
        self._lock = threading.RLock()
        self._active_tool_nodes: Dict[str, str] = {}
        self.data: Dict[str, Any] = {
            "trace_id": self.trace_id,
            "mail_path": str(mail_path),
            "mail_name": mail_path.name,
            "mail_data": _json_value(mail_data or {}),
            "started_at": now.isoformat(),
            "updated_at": now.isoformat(),
            "status": "running",
            "nodes": [],
            "edges": [],
            "events": [],
        }
        self._persist()

    def node(
        self,
        node_id: str,
        label: str,
        status: str = "running",
        data: Any = None,
        category: str = "process",
    ) -> None:
        """Erstellt oder aktualisiert einen Prozessknoten.

        Args:
            node_id: Innerhalb des Traces eindeutige Knoten-ID.
            label: Sichtbare Beschriftung.
            status: ``pending``, ``running``, ``completed``, ``skipped`` oder ``failed``.
            data: Im Detailfenster anzuzeigende Daten.
            category: Fachliche Kategorie zur grafischen Gruppierung.

        Returns:
            None
        """
        with self._lock:
            existing = next((item for item in self.data["nodes"] if item["id"] == node_id), None)
            node_data = {
                "id": node_id,
                "label": label,
                "status": status,
                "category": category,
                "data": _json_value(data),
                "updated_at": self._now(),
            }
            if existing is None:
                self.data["nodes"].append(node_data)
            else:
                existing.update(node_data)
            self._event("node", node_id, status, data)
            self._persist()

    def edge(
        self,
        source: str,
        target: str,
        label: str = "",
        data: Any = None,
        status: str = "completed",
    ) -> None:
        """Erstellt oder aktualisiert eine Kante samt übertragener Daten.

        Args:
            source: ID des Startknotens.
            target: ID des Zielknotens.
            label: Kurze Bezeichnung des Datenflusses.
            data: Über die Kante übertragene Daten.
            status: Status der Datenübertragung.

        Returns:
            None
        """
        edge_id = f"{source}__{target}"
        with self._lock:
            existing = next((item for item in self.data["edges"] if item["id"] == edge_id), None)
            edge_data = {
                "id": edge_id,
                "from": source,
                "to": target,
                "label": label,
                "status": status,
                "data": _json_value(data),
                "updated_at": self._now(),
            }
            if existing is None:
                self.data["edges"].append(edge_data)
            else:
                existing.update(edge_data)
            self._event("edge", edge_id, status, data)
            self._persist()

    def tool(self, name: str, arguments: Any, result: Any = None, error: Any = None) -> None:
        """Erfasst einen Tool-Aufruf als eigenen Knoten im aktuellen Lauf.

        Args:
            name: Name des aufgerufenen Tools.
            arguments: An das Tool übergebene Argumente.
            result: Rückgabe des Tools.
            error: Optionaler Ausführungsfehler.

        Returns:
            None
        """
        node_id = self._active_tool_nodes.get(name)
        if node_id is None:
            node_id = f"tool_{len([node for node in self.data['nodes'] if node['id'].startswith('tool_')]) + 1}_{name}"
            self._active_tool_nodes[name] = node_id
        status = "failed" if error else ("completed" if result is not None else "running")
        payload = {"arguments": arguments, "result": result, "error": error}
        self.node(node_id, f"Tool: {name}", status, payload, "tool")
        self.edge("llm", node_id, "Tool-Aufruf", arguments, status)
        if result is not None or error is not None:
            self.edge(node_id, "llm", "Tool-Ergebnis", result if error is None else error, status)
            self._active_tool_nodes.pop(name, None)

    def finish(self, status: str = "completed", result: Any = None) -> None:
        """Schließt den Trace mit Ergebnis oder Fehler ab.

        Args:
            status: Abschlussstatus.
            result: Gesamtergebnis des Laufs.

        Returns:
            None
        """
        with self._lock:
            self.data["status"] = status
            self.data["result"] = _json_value(result)
            self.data["finished_at"] = self._now()
            self._persist()

    def skip_if_pending(self, node_id: str, label: str, data: Any = None, category: str = "process") -> None:
        """Markiert einen noch offenen Knoten als übersprungen.

        Args:
            node_id: ID des möglicherweise offenen Knotens.
            label: Sichtbare Knotenbezeichnung.
            data: Begründung oder ergänzende Daten.
            category: Fachliche Kategorie des Knotens.

        Returns:
            None
        """
        with self._lock:
            existing = next((item for item in self.data["nodes"] if item["id"] == node_id), None)
            if existing is None or existing.get("status") in {"pending", "running"}:
                self.node(node_id, label, "skipped", data, category)

    def snapshot(self) -> Dict[str, Any]:
        """Liefert eine unabhängige Momentaufnahme des Traces.

        Returns:
            Dict[str, Any]: Vollständig JSON-kompatible Trace-Daten.
        """
        with self._lock:
            return json.loads(json.dumps(self.data, ensure_ascii=False))

    def _event(self, event_type: str, item_id: str, status: str, data: Any) -> None:
        """Ergänzt intern ein chronologisches Diagnoseereignis."""
        self.data["events"].append(
            {
                "time": self._now(),
                "type": event_type,
                "id": item_id,
                "status": status,
                "data": _json_value(data),
            }
        )

    def _persist(self) -> None:
        """Schreibt den Trace atomar und benachrichtigt die Oberfläche."""
        self.data["updated_at"] = self._now()
        temporary_path = self.path.with_suffix(".json.tmp")
        temporary_path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary_path.replace(self.path)
        if self.on_change:
            try:
                self.on_change(self.snapshot())
            except Exception:
                logger.debug("Trace-Callback konnte nicht ausgeführt werden.", exc_info=True)

    @staticmethod
    def _now() -> str:
        """Liefert einen Zeitzonen-behafteten Zeitstempel."""
        return datetime.now(ZoneInfo("Europe/Berlin")).isoformat()


def load_process_traces(storage_dir: Path) -> List[Dict[str, Any]]:
    """Lädt alle gespeicherten Traces, neueste zuerst.

    Args:
        storage_dir: Verzeichnis mit Trace-JSON-Dateien.

    Returns:
        List[Dict[str, Any]]: Lesbare Traces; beschädigte Dateien werden übersprungen.
    """
    traces = []
    if not storage_dir.exists():
        return traces
    for trace_path in sorted(storage_dir.glob("*.json"), reverse=True):
        try:
            traces.append(json.loads(trace_path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            logger.warning("Ungültiger Prozess-Trace wird übersprungen: %s", trace_path, exc_info=True)
    return traces
