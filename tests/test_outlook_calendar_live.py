"""Live-Test für Outlook-Kalendereinträge (nur lokal, nur mit Opt-in).

Aufruf (PowerShell):
    $env:MCP_UNI_LIVE_OUTLOOK_TEST = "1"
    python -m pytest tests/test_outlook_calendar_live.py -s

Der Test legt einen Termin im Standardkalender an, prüft die Uhrzeit nach dem
Zurücklesen und löscht den Termin wieder. Es werden keine Einladungen versendet.
"""

import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or os.environ.get("MCP_UNI_LIVE_OUTLOOK_TEST") != "1",
    reason="Live-Outlook-Test: nur unter Windows und mit MCP_UNI_LIVE_OUTLOOK_TEST=1.",
)


def _as_datetime(value: object) -> datetime:
    """Wandelt einen von Outlook gelieferten Zeitwert in ein naives datetime um.

    Args:
        value (object): datetime-Objekt oder String (z.B. '2027-01-11 13:30:00').

    Returns:
        datetime: Naives datetime in lokaler Zeit.
    """
    if isinstance(value, str):
        return datetime.fromisoformat(value.strip())
    return value.replace(tzinfo=None)  # type: ignore[attr-defined]


def test_calendar_appointment_time_is_not_shifted() -> None:
    """Legt einen Termin an und prüft, dass Start/Ende der gewünschten Ortszeit entsprechen.

    Args:
        Keine.

    Returns:
        None
    """
    win32com_client = pytest.importorskip("win32com.client")

    tz = ZoneInfo("Europe/Berlin")
    # Zukünftiger Termin in 30 Tagen, 13:30 Uhr Berliner Zeit.
    dt_start = (datetime.now(tz) + timedelta(days=30)).replace(
        hour=13, minute=30, second=0, microsecond=0
    )
    dt_end = dt_start + timedelta(minutes=30)

    outlook = win32com_client.Dispatch("Outlook.Application")
    namespace = outlook.GetNamespace("MAPI")
    calendar_folder = namespace.GetDefaultFolder(9)  # olFolderCalendar

    appointment = calendar_folder.Items.Add(1)  # olAppointmentItem
    try:
        appointment.Subject = "MCP University Zeitzonen-Test (wird gelöscht)"
        # Identisch zur Implementierung in engine.py / tool_server.py
        appointment.Start = dt_start.strftime("%Y-%m-%d %H:%M")
        appointment.End = dt_end.strftime("%Y-%m-%d %H:%M")
        appointment.Save()

        # Je nach pywin32-Version liefert Outlook datetime oder String zurück.
        stored_start = _as_datetime(appointment.Start)
        stored_end = _as_datetime(appointment.End)
        print(f"Gewünscht: {dt_start:%Y-%m-%d %H:%M} - {dt_end:%H:%M}")
        print(f"Outlook:   {stored_start} - {stored_end}")

        assert (stored_start.year, stored_start.month, stored_start.day) == (
            dt_start.year,
            dt_start.month,
            dt_start.day,
        )
        assert (stored_start.hour, stored_start.minute) == (13, 30)
        assert (stored_end.hour, stored_end.minute) == (14, 0)
    finally:
        appointment.Delete()
