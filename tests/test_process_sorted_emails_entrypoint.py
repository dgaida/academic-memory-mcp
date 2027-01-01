"""Regressionstests für den direkten Start des E-Mail-Verarbeitungsskripts."""

import os
import subprocess
import sys
from pathlib import Path


def test_process_sorted_emails_help_imports_neighboring_nicegui_module() -> None:
    """Prüft den Importpfad bei ``python scripts/process_sorted_emails.py``.

    Returns:
        None
    """
    project_root = Path(__file__).resolve().parents[1]
    script_path = project_root / "scripts" / "process_sorted_emails.py"
    environment = os.environ.copy()
    package_paths = [
        project_root,
        project_root / "packages" / "email_classifier" / "src",
        project_root / "packages" / "parser" / "src",
    ]
    environment["PYTHONPATH"] = os.pathsep.join(
        [str(path) for path in package_paths]
        + ([environment["PYTHONPATH"]] if environment.get("PYTHONPATH") else [])
    )

    result = subprocess.run(
        [sys.executable, str(script_path), "--help"],
        cwd=project_root,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert "--port" in result.stdout

    neighboring_import = subprocess.run(
        [
            sys.executable,
            "-c",
            "from process_sorted_emails_nicegui import run_nicegui_gui; assert callable(run_nicegui_gui)",
        ],
        cwd=script_path.parent,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert neighboring_import.returncode == 0, neighboring_import.stderr


def test_process_sorted_emails_default_config_is_classifier_paths() -> None:
    """Prüft, dass classifier_paths.yaml der Standardwert für --config und EmailController ist.

    Returns:
        None.
    """
    from email_classifier.controller import EmailController

    project_root = Path(__file__).resolve().parents[1]
    script_text = (project_root / "scripts" / "process_sorted_emails.py").read_text(encoding="utf-8")
    assert 'default="config/classifier_paths.yaml"' in script_text

    controller = EmailController(use_action_classifier=False)
    assert controller.config_path == "config/classifier_paths.yaml"
