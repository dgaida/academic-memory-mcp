"""Tests für die Robustheit der process_sorted_emails GUI-Handler bei gelöschten E-Mail-Dateien."""

from pathlib import Path
from unittest.mock import MagicMock, patch

# Capture click handlers globally
click_handlers = {}
# Capture change registrations globally
change_calls = []

class DummyBlock:
    """Dummy-Block zur Simulation von Gradio-Komponenten in Tests."""

    _id = 0

    def __init__(self, *args, **kwargs):
        """Initialisiert den DummyBlock."""
        self.children = []
        self._id = 0
        self.kwargs = kwargs

    def __getattr__(self, name):
        """Fängt Attributzugriffe ab."""
        return MagicMock()

    def __enter__(self):
        """Context Manager Entry."""
        return self

    def __exit__(self, *args):
        """Context Manager Exit."""
        pass

    def change(self, fn, *args, **kwargs):
        """Mockt die change-Methode von Gradio-Komponenten."""
        change_calls.append({"fn": fn, "args": args, "kwargs": kwargs, "self": self})
        return MagicMock()

    def click(self, fn, *args, **kwargs):
        """Mockt die click-Methode von Gradio-Komponenten."""
        if fn.__name__ == "handle_remove_to_tab2":
            click_handlers["remove_to_tab2"] = fn
        elif fn.__name__ == "relocate_remaining":
            click_handlers["relocate_remaining"] = fn
        return MagicMock()

# Global dict to store captured functions
captured_funcs = {}

def test_gui_handlers_with_missing_files(tmp_path):
    """Testet, dass die GUI-Handler bei fehlenden E-Mail-Dateien nicht abstürzen und sich korrekt verhalten.

    Args:
        tmp_path: Pytest Fixture für ein temporäres Verzeichnis.

    Returns:
        None
    """
    controller = MagicMock()
    # Mock suggested action options
    controller.ACTION_OPTIONS = [
        "1) Antwort schreiben.",
        "2) Antwort schreiben mit einem Terminvorschlag.",
        "3) Termin im Kalender anlegen und Person dazu einladen.",
        "4) E-Mail nur archivieren.",
        "5) Aufgabe im Kalender anlegen zum Lesen des Anhangs.",
        "6) Termin für Kolloquium in Kalender anlegen.",
    ]
    controller.relocate_emails.return_value = []

    # Capture decorated render function
    def mock_render(*args, **kwargs):
        def decorator(fn):
            captured_funcs[fn.__name__] = fn
            return fn
        return decorator

    # Create dummy email paths (one existing, one missing)
    existing_mail = tmp_path / "existing.msg"
    existing_mail.write_text("existing content")
    missing_mail = tmp_path / "missing.msg" # does not exist

    # Dummy emails list
    t1_mails_data = [
        {"lastname": "Muster", "class": "Other", "folder": "Inbox", "path": str(existing_mail)},
        {"lastname": "Schulz", "class": "Other", "folder": "Inbox", "path": str(missing_mail)}
    ]

    # Patch all Gradio layout and components with DummyBlock to avoid runtime layout/page attributes resolution errors
    with patch("gradio.render", side_effect=mock_render), \
         patch("gradio.Row", DummyBlock), \
         patch("gradio.Column", DummyBlock), \
         patch("gradio.Group", DummyBlock), \
         patch("gradio.Checkbox", DummyBlock), \
         patch("gradio.Button", DummyBlock), \
         patch("gradio.Markdown", DummyBlock), \
         patch("gradio.State", DummyBlock), \
         patch("gradio.Textbox", DummyBlock), \
         patch("gradio.Tabs", DummyBlock), \
         patch("gradio.Tab", DummyBlock), \
         patch("gradio.Blocks.launch"):

        # Import run_gradio_gui inside patch context to ensure decorator is mocked during import
        from scripts.process_sorted_emails import run_gradio_gui

        # Run GUI setup which registers decorators
        run_gradio_gui(controller, tmp_path)

        # Confirm we successfully captured the render function
        assert "render_tab1" in captured_funcs

        # Call the render function to instantiate the buttons and capture click handlers
        captured_funcs["render_tab1"](t1_mails_data)

        # Confirm we successfully captured the click handlers
        assert "remove_to_tab2" in click_handlers
        assert "relocate_remaining" in click_handlers

        # Test 1: Test handle_remove_to_tab2 where a selected mail is missing
        handle_remove = click_handlers["remove_to_tab2"]

        # selected info: idx 1 (Schulz - missing) and idx 0 (Muster - existing) are selected.
        # all_states consists of: checkboxes (selected: [True, True]), attachments (both False)
        all_states = [True, True, False, False]

        # Since handle_remove yields generators (it uses yield from remove_to_tab2_logic),
        # we iterate over its yields.
        generator = handle_remove(t1_mails_data, [], *all_states)
        yields = list(generator)

        # Inspect the yielded states:
        first_yield = yields[0]
        new_t1_state = first_yield[0]
        current_t2_state = first_yield[1]
        status_msg = first_yield[2]

        # Schulz (missing) should be popped from t1 and skipped from t2
        assert len(new_t1_state) == 0 # both got popped
        assert len(current_t2_state) == 1 # only existing mail "Muster" moved to Tab 2!
        assert current_t2_state[0]["lastname"] == "Muster"
        assert "Schulz" in status_msg # Status message informs about missing mail!

        # Test 2: Test relocate_remaining where some verbleibenden emails are missing
        handle_relocate = click_handlers["relocate_remaining"]

        # If t1_mails has Muster (exists) and Schulz (missing)
        # simulate relocate_remaining(t1_mails, *att_states)
        res_t1, res_msg = handle_relocate(t1_mails_data, False, False)

        # Schulz (missing) should be filtered out first, and controller.relocate_emails called only on Muster (existing)
        controller.relocate_emails.assert_called_once()
        called_args = controller.relocate_emails.call_args[0][0]
        assert len(called_args) == 1
        assert called_args[0]["lastname"] == "Muster"
        assert res_t1 == [] # Muster was successfully relocated, list of t1 is empty now!
        assert "Schulz" not in [m["lastname"] for m in res_t1]


class CapturingDummyBlock(DummyBlock):
    """Subklasse zur Erfassung von handle_tab2_process."""

    def click(self, fn, *args, **kwargs):
        """Mockt click und speichert handle_tab2_process."""
        super().click(fn, *args, **kwargs)
        if fn.__name__ == "handle_tab2_process":
            click_handlers["handle_tab2_process"] = fn
        return MagicMock()


def test_handle_tab2_process_updates_state(tmp_path):
    """Testet, dass handle_tab2_process die t2_mails-Liste mit neuen Pfaden und Klassen aktualisiert.

    Args:
        tmp_path: Pytest Fixture für ein temporäres Verzeichnis.

    Returns:
        None
    """
    controller = MagicMock()
    controller.ACTION_OPTIONS = [
        "1) Antwort schreiben.",
        "2) Antwort schreiben mit einem Terminvorschlag.",
        "3) Termin im Kalender anlegen und Person dazu einladen.",
        "4) E-Mail nur archivieren.",
        "5) Aufgabe im Kalender anlegen zum Lesen des Anhangs.",
        "6) Termin für Kolloquium in Kalender anlegen.",
    ]
    # Mock relocate_emails to simulate updating the change with new_path and new_identifier_path
    def mock_relocate(changes):
        for change in changes:
            change["new_path"] = tmp_path / "new_existing.msg"
            change["new_identifier_path"] = tmp_path
        return []
    controller.relocate_emails.side_effect = mock_relocate
    controller.execute_action.return_value = "Aktion erfolgreich ausgeführt"

    # Capture decorated render function
    def mock_render(*args, **kwargs):
        def decorator(fn):
            captured_funcs[fn.__name__] = fn
            return fn
        return decorator

    with patch("gradio.render", side_effect=mock_render), \
         patch("gradio.Row", CapturingDummyBlock), \
         patch("gradio.Column", CapturingDummyBlock), \
         patch("gradio.Group", CapturingDummyBlock), \
         patch("gradio.Checkbox", CapturingDummyBlock), \
         patch("gradio.Button", CapturingDummyBlock), \
         patch("gradio.Markdown", CapturingDummyBlock), \
         patch("gradio.State", CapturingDummyBlock), \
         patch("gradio.Textbox", CapturingDummyBlock), \
         patch("gradio.Dropdown", CapturingDummyBlock), \
         patch("gradio.Tabs", CapturingDummyBlock), \
         patch("gradio.Tab", CapturingDummyBlock), \
         patch("gradio.Blocks.launch"):

        from scripts.process_sorted_emails import run_gradio_gui
        run_gradio_gui(controller, tmp_path)

        assert "render_tab2" in captured_funcs

        # Setup initial t2_mails list
        initial_t2_mails = [
            {
                "lastname": "Muster",
                "class": "Other",
                "folder": "Inbox",
                "path": str(tmp_path / "existing.msg"),
                "latest_mail": str(tmp_path / "existing.msg")
            }
        ]

        # Call render_tab2 to bind states and capture click handler
        captured_funcs["render_tab2"](initial_t2_mails)

        assert "handle_tab2_process" in click_handlers
        handle_tab2_process = click_handlers["handle_tab2_process"]

        # Arguments of handle_tab2_process: t2_mails, *args (sels, acts, atts, instructions)
        # Sels = ["Klausuren"], Acts = ["1) Antwort schreiben."],
        # Atts = [False], Instructions = ["Bitte Zoom vorschlagen"],
        # Skills = ["Labor-Schließberechtigung"]
        updated_t2_mails, msg = handle_tab2_process(
            initial_t2_mails,
            "Klausuren",
            "1) Antwort schreiben.",
            False,
            "Bitte Zoom vorschlagen",
            "Labor-Schließberechtigung",
        )

        # Verify that the returned state is updated correctly
        assert len(updated_t2_mails) == 1
        updated_mail = updated_t2_mails[0]
        assert updated_mail["lastname"] == "Muster"
        assert updated_mail["class"] == "Klausuren"
        assert updated_mail["path"] == Path(tmp_path / "new_existing.msg")
        assert updated_mail["latest_mail"] == Path(tmp_path / "new_existing.msg")
        assert updated_mail["identifier_path"] == Path(tmp_path)
        assert updated_mail["suggested_action"] == "1) Antwort schreiben."
        assert updated_mail["save_attachments"] is False
        assert updated_mail["instructions"] == "Bitte Zoom vorschlagen"
        assert "Aktionen:" in msg
        assert "Muster: Aktion erfolgreich ausgeführt" in msg
        # Verify controller.execute_action was called with instructions
        controller.execute_action.assert_called_once()
        call_kwargs = controller.execute_action.call_args[1]
        assert call_kwargs.get("instructions") == "Bitte Zoom vorschlagen"


def test_handle_tab2_process_uses_mail_skill(tmp_path):
    """Testet, dass die Tab-2-Aktion 'Nutze Skill' den Mail-Skill ausführt.

    Args:
        tmp_path: Pytest Fixture für ein temporäres Verzeichnis.

    Returns:
        None
    """
    controller = MagicMock()
    controller.ACTION_OPTIONS = [
        "1) Antwort schreiben.",
        "2) E-Mail nur archivieren.",
    ]
    controller.class_paths = {"Other": tmp_path}

    def mock_relocate(changes):
        """Mockt das Archivieren und setzt neue Pfade.

        Args:
            changes: Die zu archivierenden Änderungsdaten.

        Returns:
            list: Leere Fehlerliste.
        """
        for change in changes:
            change["new_path"] = tmp_path / "archived.msg"
        return []

    controller.relocate_emails.side_effect = mock_relocate
    controller.execute_mail_skill.return_value = "Skill ausgeführt"

    def mock_render(*args, **kwargs):
        """Mockt gr.render und speichert die Render-Funktionen.

        Args:
            *args: Positionsargumente.
            **kwargs: Schlüsselwortargumente.

        Returns:
            Callable: Dekorator für die Render-Funktion.
        """
        def decorator(fn):
            """Speichert die dekorierte Funktion.

            Args:
                fn: Die zu speichernde Funktion.

            Returns:
                Callable: Die unveränderte Funktion.
            """
            captured_funcs[fn.__name__] = fn
            return fn

        return decorator

    with patch("gradio.render", side_effect=mock_render), \
         patch("gradio.Row", CapturingDummyBlock), \
         patch("gradio.Column", CapturingDummyBlock), \
         patch("gradio.Group", CapturingDummyBlock), \
         patch("gradio.Checkbox", CapturingDummyBlock), \
         patch("gradio.Button", CapturingDummyBlock), \
         patch("gradio.Markdown", CapturingDummyBlock), \
         patch("gradio.State", CapturingDummyBlock), \
         patch("gradio.Textbox", CapturingDummyBlock), \
         patch("gradio.Dropdown", CapturingDummyBlock), \
         patch("gradio.Tabs", CapturingDummyBlock), \
         patch("gradio.Tab", CapturingDummyBlock), \
         patch("gradio.Blocks.launch"):
        from scripts.process_sorted_emails import run_gradio_gui

        run_gradio_gui(controller, tmp_path)
        mail_file = tmp_path / "mail.msg"
        mail_file.write_text("dummy", encoding="utf-8")
        mails = [
            {
                "lastname": "Mustermann",
                "class": "Other",
                "folder": "Inbox",
                "path": str(mail_file),
                "suggested_action": "Nutze Skill",
            }
        ]
        captured_funcs["render_tab2"](mails)
        handle_tab2_process = click_handlers["handle_tab2_process"]

        _, msg = handle_tab2_process(
            mails,
            "Other",
            "Nutze Skill",
            False,
            "",
            "Labor-Schließberechtigung",
        )

    controller.execute_mail_skill.assert_called_once()
    assert "Skill ausgeführt" in msg


def test_relocate_remaining_partial_failure(tmp_path):
    """Testet, dass relocate_remaining bei einem Fehler für eine Mail (z.B. WinError 32)
    die erfolgreich verschobenen Mails aus Tab 1 entfernt und nur die fehlgeschlagene Mail behält.

    Args:
        tmp_path: Pytest Fixture für ein temporäres Verzeichnis.

    Returns:
        None
    """
    controller = MagicMock()
    controller.ACTION_OPTIONS = [
        "1) Antwort schreiben.",
        "2) Antwort schreiben mit einem Terminvorschlag.",
        "3) Termin im Kalender anlegen und Person dazu einladen.",
        "4) E-Mail nur archivieren.",
        "5) Aufgabe im Kalender anlegen zum Lesen des Anhangs.",
        "6) Termin für Kolloquium in Kalender anlegen.",
    ]

    mail1 = tmp_path / "mail1.msg"
    mail1.write_text("mail 1 content")
    mail2 = tmp_path / "mail2.msg"
    mail2.write_text("mail 2 content")

    t1_mails_data = [
        {"lastname": "Muster", "class": "Other", "folder": "Inbox", "path": str(mail1)},
        {"lastname": "Schulz", "class": "Other", "folder": "Inbox", "path": str(mail2)}
    ]

    # Mock relocate_emails to simulate partial success/failure
    def mock_relocate_emails(changes):
        errors = []
        for change in changes:
            if change["lastname"] == "Muster":
                change["new_path"] = tmp_path / "new_mail1.msg"
            else:
                err = f"Unerwarteter Fehler bei Verarbeitung von Schulz: [WinError 32] Der Prozess kann nicht auf die Datei zugreifen, da sie von einem anderen Prozess verwendet wird: '{mail2}'"
                errors.append(err)
        return errors

    controller.relocate_emails.side_effect = mock_relocate_emails

    def mock_render(*args, **kwargs):
        def decorator(fn):
            captured_funcs[fn.__name__] = fn
            return fn
        return decorator

    with patch("gradio.render", side_effect=mock_render), \
         patch("gradio.Row", DummyBlock), \
         patch("gradio.Column", DummyBlock), \
         patch("gradio.Group", DummyBlock), \
         patch("gradio.Checkbox", DummyBlock), \
         patch("gradio.Button", DummyBlock), \
         patch("gradio.Markdown", DummyBlock), \
         patch("gradio.State", DummyBlock), \
         patch("gradio.Textbox", DummyBlock), \
         patch("gradio.Tabs", DummyBlock), \
         patch("gradio.Tab", DummyBlock), \
         patch("gradio.Blocks.launch"):

        from scripts.process_sorted_emails import run_gradio_gui
        run_gradio_gui(controller, tmp_path)

        captured_funcs["render_tab1"](t1_mails_data)
        handle_relocate = click_handlers["relocate_remaining"]

        res_t1, res_msg = handle_relocate(t1_mails_data, False, False)

        # Muster succeeded -> removed from Tab 1
        # Schulz failed -> kept in Tab 1
        assert len(res_t1) == 1
        assert res_t1[0]["lastname"] == "Schulz"
        assert "Fehler beim Verschieben:" in res_msg
        assert "[WinError 32]" in res_msg


def test_action_dd_change_unmetered(tmp_path):
    """Testet, dass action_dd.change mit queue=False und show_progress='hidden' registriert wird.

    Args:
        tmp_path: Pytest Fixture für ein temporäres Verzeichnis.

    Returns:
        None
    """
    controller = MagicMock()
    controller.ACTION_OPTIONS = [
        "1) Antwort schreiben.",
        "2) E-Mail nur archivieren.",
    ]
    controller.class_paths = {"Other": tmp_path}

    def mock_render(*args, **kwargs):
        def decorator(fn):
            captured_funcs[fn.__name__] = fn
            return fn
        return decorator

    change_calls.clear()

    with patch("gradio.render", side_effect=mock_render), \
         patch("gradio.Row", CapturingDummyBlock), \
         patch("gradio.Column", CapturingDummyBlock), \
         patch("gradio.Group", CapturingDummyBlock), \
         patch("gradio.Checkbox", CapturingDummyBlock), \
         patch("gradio.Button", CapturingDummyBlock), \
         patch("gradio.Markdown", CapturingDummyBlock), \
         patch("gradio.State", CapturingDummyBlock), \
         patch("gradio.Textbox", CapturingDummyBlock), \
         patch("gradio.Dropdown", CapturingDummyBlock), \
         patch("gradio.Tabs", CapturingDummyBlock), \
         patch("gradio.Tab", CapturingDummyBlock), \
         patch("gradio.Blocks.launch"):

        from scripts.process_sorted_emails import run_gradio_gui
        run_gradio_gui(controller, tmp_path)

        mail_file = tmp_path / "test.msg"
        mail_file.write_text("dummy")

        mails = [
            {
                "lastname": "Mustermann",
                "class": "Other",
                "folder": "Inbox",
                "path": str(mail_file),
                "suggested_action": "1) Antwort schreiben."
            }
        ]

        captured_funcs["render_tab2"](mails)

        assert len(change_calls) >= 1
        found_action_change = False
        for call in change_calls:
            kwargs = call["kwargs"]
            if kwargs.get("queue") is False and kwargs.get("show_progress") == "hidden":
                found_action_change = True
                break

        assert found_action_change, "action_dd.change muss queue=False und show_progress='hidden' verwenden."
