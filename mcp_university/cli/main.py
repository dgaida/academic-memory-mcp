"""Kommandozeilen-Schnittstelle (CLI) für das MCP University System."""
import typer
import logging
from logging.handlers import RotatingFileHandler
from ..crawler.crawler import Crawler, run_index_or_profile
from ..config import get_config
from ..metadata.store import MetadataStore
from academic_parser.factory import ParserFactory
from ..summarizer.engine import Summarizer
from ..summarizer.profiler import PersonProfiler
from ..retrieval.index import SearchIndex, perform_search
from ..mcp_server.server import create_server
from ..knowledge_graph.engine import KnowledgeGraphEngine, build_knowledge_graph
from .db import db_app
from .memory import memory_app
import yaml  # noqa: F401

profiles_app = typer.Typer(help="Verwaltung von Personen-Steckbriefen")

@profiles_app.command("update")
def profiles_update(
    email: str = typer.Option(None, "--email", "-e", help="E-Mail-Adresse der zu aktualisierenden Person."),
    debug: bool = typer.Option(False, "--debug", "-d", help="Debug-Logging aktivieren")
) -> None:
    """Aktualisiert Personen-Steckbriefe."""
    setup_logging(debug)
    profiler = PersonProfiler()
    if email:
        print(f"Aktualisiere Steckbrief für {email}...")
        profiler.update_profile(email)
    else:
        print("Aktualisiere alle Steckbriefe...")
        profiler.update_all_profiles()
    print("Fertig.")


logger = logging.getLogger(__name__)

graph_app = typer.Typer(help="Verwaltung des Wissensgraphen")


@graph_app.command("build")
def graph_build(debug: bool = typer.Option(False, "--debug", "-d", help="Debug-Logging aktivieren")) -> None:
    """Baut den Wissensgraphen basierend auf den vorhandenen Zusammenfassungen auf."""
    setup_logging(debug)
    cfg = get_config()
    store = MetadataStore(cfg.sqlite_path)
    summarizer = Summarizer(cfg.llm.model, cfg.llm.base_url)
    graph_engine = KnowledgeGraphEngine(store, summarizer)

    build_knowledge_graph(cfg, store, summarizer, graph_engine)


@graph_app.command("visualize")
def graph_visualize(
    filter: str = typer.Option(None, "--filter", "-f", help="Filtert den Graphen nach einem Knotennamen."),
    debug: bool = typer.Option(False, "--debug", "-d", help="Debug-Logging aktivieren")
) -> None:
    """Generiert eine interaktive HTML-Visualisierung des Wissensgraphen."""
    setup_logging(debug)
    from scripts.visualize_knowledge_graph import main as run_viz

    import sys
    original_argv = sys.argv
    sys.argv = ["visualize_knowledge_graph.py"]
    if filter:
        sys.argv.extend(["--filter", filter])

    try:
        run_viz()
    finally:
        sys.argv = original_argv


app = typer.Typer(help="MCP University Memory System CLI - Lokales Wissensmanagement für die Universität")
app.add_typer(graph_app, name="graph")
app.add_typer(db_app, name="db")
app.add_typer(profiles_app, name="profiles")
app.add_typer(memory_app, name="memory")

def setup_logging(debug: bool) -> None:
    """Konfiguriert das Logging für Konsole und Datei."""
    cfg = get_config()
    log_dir = cfg.log_path
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "mcp-university.log"

    # Basis-Konfiguration für das Root-Logging
    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)

    # Formatter
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')

    # Console Handler
    console_level = logging.DEBUG if debug else logging.INFO
    console_handler = logging.StreamHandler()
    console_handler.setLevel(console_level)
    console_handler.setFormatter(formatter)

    # File Handler (immer DEBUG)
    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=10*1024*1024, # 10MB
        backupCount=5,
        encoding='utf-8'
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)

    # Vorhandene Handler entfernen, um Duplikate zu vermeiden
    if logger.hasHandlers():
        logger.handlers.clear()

    logger.addHandler(console_handler)
    logger.addHandler(file_handler)

    # HTTP-Clients protokollieren auf DEBUG vollständige Request-Bodies. Diese
    # können bei der OKF-Erzeugung komplette Dokumentinhalte enthalten und
    # dürfen daher auch im Debug-Modus nicht in den Logdateien landen.
    for noisy_logger_name in ("openai", "httpx", "httpcore"):
        logging.getLogger(noisy_logger_name).setLevel(logging.WARNING)

@app.command()
def index(
    debug: bool = typer.Option(False, "--debug", "-d", help="Debug-Logging aktivieren"),
    profile: str = typer.Option(None, "--profile", "-p", help="Erstellt einen Steckbrief für die angegebene E-Mail-Adresse anstatt zu indexieren.")
) -> None:
    """Startet den vollständigen Indexierungsprozess aller konfigurierten Ordner oder erstellt einen Personen-Steckbrief."""
    setup_logging(debug)
    cfg = get_config()

    run_index_or_profile(profile, cfg)

@app.command()
def search(
    query: str,
    debug: bool = typer.Option(False, "--debug", "-d", help="Debug-Logging aktivieren")
) -> None:
    """Führt eine hybride Suche über die indexierten Dokumente aus und generiert eine Antwort.

    Args:
        query: Der Suchbegriff oder die Frage.
        debug: Wenn True, wird Debug-Logging aktiviert.
    """
    setup_logging(debug)
    cfg = get_config()
    store = MetadataStore(cfg.sqlite_path)
    idx = SearchIndex(str(cfg.qdrant_path), cfg.embeddings.model, store=store)

    perform_search(query, cfg, store, idx)

@app.command()
def watch(
    debug: bool = typer.Option(False, "--debug", "-d", help="Debug-Logging aktivieren"),
    gui: bool = typer.Option(False, "--gui", help="NiceGUI-Statusoberfläche starten"),
    host: str = typer.Option("127.0.0.1", "--host", help="Bind-Adresse der Watchdog-GUI"),
    port: int = typer.Option(8088, "--port", help="Port der Watchdog-GUI"),
    open_browser: bool = typer.Option(True, "--open-browser/--no-open-browser", help="Browser für die GUI öffnen"),
) -> None:
    """Startet den Watchdog optional mit einer NiceGUI-Statusoberfläche."""
    setup_logging(debug)
    from ..crawler.watcher import Watcher, enforce_primary_ollama_config
    cfg = enforce_primary_ollama_config(get_config())
    store = MetadataStore(cfg.sqlite_path)
    academic_parser = ParserFactory(cfg.data_dir / "cache")
    summarizer = Summarizer(cfg.llm.model, cfg.llm.base_url)
    idx = SearchIndex(str(cfg.qdrant_path), cfg.embeddings.model, store=store)

    crawler = Crawler(cfg, store, academic_parser, summarizer, idx)
    watcher = Watcher(crawler)
    if gui:
        from ..crawler.watcher_gui import run_watchdog_gui

        run_watchdog_gui(watcher, host=host, port=port, open_browser=open_browser)
    else:
        watcher.start()

@app.command("watch-install-startup")
def watch_install_startup(
    debug: bool = typer.Option(False, "--debug", "-d", help="Watchdog im Autostart mit Debug-Logging starten"),
    gui: bool = typer.Option(
        True,
        "--gui/--no-gui",
        help="Watchdog im Autostart mit NiceGUI-Oberfläche starten",
    ),
    task_name: str = typer.Option("MCP University Watchdog", "--task-name", help="Name der geplanten Windows-Aufgabe")
) -> None:
    """Installiert den Watchdog als Windows-Autostart-Aufgabe beim Benutzer-Login."""
    setup_logging(debug)
    from pathlib import Path
    from ..crawler.watcher import install_windows_startup_task

    startup_entry = install_windows_startup_task(task_name, Path.cwd(), debug=debug, gui=gui)
    print(f"Windows-Autostart für '{task_name}' wurde installiert.")
    print(f"Autostart-Eintrag: {startup_entry}")

@app.command()
def serve_mcp(debug: bool = typer.Option(False, "--debug", "-d", help="Debug-Logging aktivieren")) -> None:
    """Startet den FastMCP-Server zur Integration in KI-Agenten."""
    setup_logging(debug)
    server = create_server()
    server.run()

if __name__ == "__main__":
    app()
