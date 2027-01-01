"""Modul für die Konfiguration des MCP University Systems."""
import logging
import os

# Configure Hugging Face Hub settings to prevent hangs and timeouts
if "HF_HUB_DISABLE_XET" not in os.environ:
    os.environ["HF_HUB_DISABLE_XET"] = "1"
if "HF_HUB_DOWNLOAD_TIMEOUT" not in os.environ:
    os.environ["HF_HUB_DOWNLOAD_TIMEOUT"] = "30"

from pathlib import Path
from urllib.parse import urljoin
from urllib.request import urlopen

from dotenv import load_dotenv
from typing import List, Dict, Any, Type, TypeVar, Union
import yaml
from pydantic import BaseModel, Field, model_validator

T = TypeVar("T", bound=BaseModel)
logger = logging.getLogger(__name__)


class LLMConfig(BaseModel):
    """Konfiguration für das Large Language Model (Ollama)."""
    model: str = "gemma2:2b"
    temperature: float = 0.0
    base_url: str = "http://localhost:11434"
    fallback_model: str | None = None
    fallback_base_url: str | None = None
    model2: str | None = None
    base_url2: str | None = None
    connection_timeout: float = 1.5
    num_ctx: int = 8192
    num_predict: int = 2048

    @model_validator(mode="after")
    def normalize_fallback_aliases(self) -> "LLMConfig":
        """Normalisiert alte und neue Namen für die Ollama-Fallback-Konfiguration.

        Returns:
            LLMConfig: Normalisierte LLM-Konfiguration.
        """
        if self.fallback_model is None and self.model2:
            self.fallback_model = self.model2
        if self.fallback_base_url is None and self.base_url2:
            self.fallback_base_url = self.base_url2
        return self

    def is_primary_available(self) -> bool:
        """Prüft, ob der primäre Ollama-Server erreichbar ist.

        Returns:
            bool: True, wenn der primäre Ollama-Server antwortet.
        """
        tags_url = urljoin(str(self.base_url).rstrip("/") + "/", "api/tags")
        try:
            with urlopen(tags_url, timeout=self.connection_timeout):
                return True
        except (OSError, ValueError):
            return False

    def resolved_model(self) -> str:
        """Gibt das aktive Ollama-Modell mit Fallback zurück.

        Returns:
            str: Modellname für den erreichbaren Ollama-Server.
        """
        if self.fallback_base_url and self.fallback_model and not self.is_primary_available():
            return self.fallback_model
        return self.model

    def resolved_base_url(self) -> str:
        """Gibt die aktive Ollama-Basis-URL mit Fallback zurück.

        Returns:
            str: Basis-URL des erreichbaren Ollama-Servers.
        """
        if self.fallback_base_url and not self.is_primary_available():
            return self.fallback_base_url
        return self.base_url


class OKFLLMConfig(BaseModel):
    """Konfiguration des Modells für die OKF-Wissensextraktion."""

    provider: str = "kiconnect"
    model: str = "openai-gpt-5.6-sol"
    fallback_model: str | None = "gemma4:31b-it"
    base_url: str | None = None
    temperature: float = 1.0
    max_tokens: int = 8192
    invalid_response_retries: int = 1


class EmbeddingConfig(BaseModel):
    """Konfiguration für das Embedding-Modell."""
    model: str = "BAAI/bge-m3"
    chunk_size: int = Field(default=768, gt=0)
    chunk_overlap: int = Field(default=128, ge=0)

    @model_validator(mode="after")
    def validate_chunking(self) -> "EmbeddingConfig":
        """Validiert die tokenbasierte Chunk-Konfiguration.

        Returns:
            EmbeddingConfig: Validierte Embedding-Konfiguration.

        Raises:
            ValueError: Wenn der Overlap nicht kleiner als die Chunkgröße ist.
        """
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("embeddings.chunk_overlap muss kleiner als embeddings.chunk_size sein.")
        return self

class RerankerConfig(BaseModel):
    """Konfiguration für das Reranker-Modell."""
    model: str = "BAAI/bge-reranker-v2-m3"

class CalendarConfig(BaseModel):
    """Konfiguration für den Kalender."""
    send_invitations_automatically: bool = False
    appointment_slots_path: str = "data/free_slots.md"

class FolderConfig(BaseModel):
    """Konfiguration der zu überwachenden Ordner und Dateitypen."""
    folders: List[str] = []
    exclude_patterns: List[str] = [".git", "node_modules", "*.tmp", "*.bak"]
    supported_extensions: List[str] = [".pdf", ".docx", ".md", ".txt", ".eml", ".msg", ".py", ".ipynb", ".json", ".html"]
    summarize_emails_individually: bool = False


class OntologyConfig(BaseModel):
    """Konfiguration für die Wissensgraph-Ontologie."""
    node_types: List[str] = ["Person", "Modul", "Unternehmen"]
    edge_types: List[str] = ["lehrt", "besucht"]
    edge_priorities: Dict[str, List[str]] = {}

class UserConfig(BaseModel):
    """Konfiguration für den Nutzer des Tools."""
    name: str = "Daniel Gaida"
    email: Union[str, List[str]] = "daniel.gaida@th-koeln.de"
    emails: List[str] = []
    # Konfigurierbare Pfade (Defaults entsprechen den früher fest verdrahteten Werten)
    profiles_dir: str = r"D:\Steckbriefe"
    training_data_dir: str = r"D:\TH_Koeln\MailTrainingData"
    email_label_manifest_path: str = "data/email_label_manifest.json"
    manual_reply_inbox_dir: str = r"D:\TH_Koeln\StudentMails2\manuell beantworten"
    manual_reply_sent_dir: str = r"D:\TH_Koeln\StudentMails2\manuell beantwortet"
    future_others_dir: str = r"D:\TH_Koeln\MailTrainingDataFuture\Others"
    po_wechsel_pdf: str = r"D:\TH_Koeln\PAV\Studierende\PO-Wechsel\InfosPOWechselHärtefall.pdf"
    okf_bundle_dir: str = "D:/PAV/okf"
    student_mails_dir: str = r"D:\TH_Koeln\StudentMails"
    student_domains_path: str = r"D:\TH_Koeln\StudentMails\student_domains.md"

    @model_validator(mode="before")
    @classmethod
    def handle_email_list(cls, data: Any) -> Any:
        """Behandelt den Fall, dass 'email' als Liste angegeben wurde."""
        if isinstance(data, dict):
            email_val = data.get("email")
            if isinstance(email_val, list):
                if not data.get("emails"):
                    data["emails"] = email_val
                data["email"] = email_val[0] if email_val else ""
        return data

class Config:
    """Zentrale Konfigurationsklasse für das MCP University System.

    Lädt Einstellungen aus YAML-Dateien im 'config/'-Verzeichnis.
    """

    def __init__(self, config_dir: Path = None) -> None:
        """Initialisiert die Konfiguration.

        Args:
            config_dir (Path, optional): Pfad zum Konfigurationsverzeichnis. Defaults to None.
        """
        if config_dir is None:
            config_dir = Path(__file__).resolve().parent.parent / "config"

        self.config_dir = config_dir
        # Umgebungsvariablen aus .env oder secrets.env laden
        load_dotenv(self.config_dir.parent / ".env")
        load_dotenv(self.config_dir.parent / "secrets.env")
        load_dotenv(self.config_dir / ".env")
        load_dotenv(self.config_dir / "secrets.env")
        self.folders = self._load_yaml(config_dir / "folders.yaml", FolderConfig)
        self.user = self._load_yaml(config_dir / "user.yaml", UserConfig)
        if not self.user.emails:
            self.user.emails = [self.user.email]
        self._sync_vba_macros()
        self.ontology = self._load_yaml(config_dir / "ontology.yaml", OntologyConfig)

        models_data = self._load_raw_yaml(config_dir / "models.yaml")
        self.calendar = CalendarConfig(**models_data.get("calendar", {}))
        self.llm = LLMConfig(**models_data.get("llm", {}))
        self._resolve_llm_fallback()
        self.okf = OKFLLMConfig(**models_data.get("okf", {}))
        self.embeddings = EmbeddingConfig(**models_data.get("embeddings", {}))
        self.reranker = RerankerConfig(**models_data.get("reranker", {}))

    def _resolve_llm_fallback(self) -> None:
        """Schaltet bei nicht erreichbarer primärer Ollama-URL auf den lokalen Fallback um.

        Returns:
            None
        """
        if not self.llm.fallback_base_url:
            return
        if self.llm.is_primary_available():
            logger.info(
                f"Primärer Ollama-Server erreichbar: {self.llm.base_url} "
                f"mit Modell {self.llm.model}."
            )
            return

        primary_base_url = self.llm.base_url
        primary_model = self.llm.model
        self.llm.base_url = self.llm.fallback_base_url
        if self.llm.fallback_model:
            self.llm.model = self.llm.fallback_model
        logger.warning(
            f"Primärer Ollama-Server nicht erreichbar: {primary_base_url}. "
            f"Nutze Fallback {self.llm.base_url} mit Modell {self.llm.model} "
            f"statt {primary_model}."
        )

    def _sync_vba_macros(self) -> None:
        """Synchronisiert das VBA-Konto in den .bas Dateien mit der Benutzerkonfiguration."""
        try:
            macro_dir = self.config_dir.parent / "outlook_macro"
            if not macro_dir.exists():
                return

            user_email = self.user.email
            if not user_email:
                return

            import re
            pattern = re.compile(
                r'(Private\s+Const\s+ACCOUNT_NAME\s+(?:As\s+String\s+)?=\s*")[^"]*(")',
                re.IGNORECASE
            )

            for bas_file in macro_dir.glob("*.bas"):
                try:
                    content = bas_file.read_text(encoding="utf-8", errors="replace")
                    if pattern.search(content):
                        new_content = pattern.sub(r'\g<1>' + user_email + r'\g<2>', content)
                        if new_content != content:
                            bas_file.write_text(new_content, encoding="utf-8")
                except Exception:
                    logger.warning(f"VBA-Makro konnte nicht synchronisiert werden: {bas_file}", exc_info=True)
        except Exception:
            logger.warning("VBA-Makro-Synchronisation fehlgeschlagen.", exc_info=True)

    def _load_yaml(self, path: Path, model_class: Type[T]) -> T:
        """Lädt eine YAML-Datei in ein Pydantic-Modell.

        Args:
            path (Path): Pfad zur YAML-Datei.
            model_class (Type[T]): Die Pydantic-Klasse.

        Returns:
            T: Instanz des Modells.
        """
        if not path.exists():
            return model_class()
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
            return model_class(**data) if data else model_class()

    def _load_raw_yaml(self, path: Path) -> Dict[str, Any]:
        """Lädt eine YAML-Datei als Dictionary.

        Args:
            path (Path): Pfad zur Datei.

        Returns:
            Dict[str, Any]: Geladene Daten.
        """
        if not path.exists():
            return {}
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}

    def _path_setting(self, env_name: str, configured_value: str) -> Path:
        """Löst einen Pfad auf; eine Umgebungsvariable überschreibt user.yaml.

        Args:
            env_name (str): Name der überschreibenden Umgebungsvariable.
            configured_value (str): Wert aus user.yaml bzw. der Standardwert.

        Returns:
            Path: Aufgelöster Pfad.
        """
        return Path(os.environ.get(env_name) or configured_value)

    @property
    def profiles_dir(self) -> Path:
        """Speicherort der Personen-Steckbriefe (Env: MCP_UNIVERSITY_PROFILES_DIR).

        Returns:
            Path: Steckbrief-Verzeichnis.
        """
        return self._path_setting("MCP_UNIVERSITY_PROFILES_DIR", self.user.profiles_dir)

    @property
    def training_data_dir(self) -> Path:
        """Verzeichnis der Mail-Trainingsdaten (Env: MCP_UNIVERSITY_TRAINING_DATA_DIR).

        Returns:
            Path: Trainingsdaten-Verzeichnis.
        """
        return self._path_setting("MCP_UNIVERSITY_TRAINING_DATA_DIR", self.user.training_data_dir)

    @property
    def email_label_manifest_path(self) -> Path:
        """Pfad des manuellen E-Mail-Zweitlabel-Manifests.

        Returns:
            Path: Aufgelöster Manifestpfad.
        """
        configured_path = self._path_setting(
            "MCP_UNIVERSITY_EMAIL_LABEL_MANIFEST_PATH",
            self.user.email_label_manifest_path,
        )
        if configured_path.is_absolute():
            return configured_path
        return self.config_dir.parent / configured_path

    @property
    def manual_reply_inbox_dir(self) -> Path:
        """Zielordner für manuell zu beantwortende Mails.

        Returns:
            Path: Zielordner.
        """
        return self._path_setting("MCP_UNIVERSITY_MANUAL_REPLY_INBOX_DIR", self.user.manual_reply_inbox_dir)

    @property
    def manual_reply_sent_dir(self) -> Path:
        """Zielordner für manuell beantwortete Mails.

        Returns:
            Path: Zielordner.
        """
        return self._path_setting("MCP_UNIVERSITY_MANUAL_REPLY_SENT_DIR", self.user.manual_reply_sent_dir)

    @property
    def future_others_dir(self) -> Path:
        """Zielordner für zukünftige Trainingsdaten der Klasse 'Others'.

        Returns:
            Path: Zielordner.
        """
        return self._path_setting("MCP_UNIVERSITY_FUTURE_OTHERS_DIR", self.user.future_others_dir)

    @property
    def po_wechsel_pdf(self) -> Path:
        """Pfad der PO-Wechsel-Infodatei, die Antworten angehängt wird.

        Returns:
            Path: PDF-Pfad.
        """
        return self._path_setting("MCP_UNIVERSITY_PO_WECHSEL_PDF", self.user.po_wechsel_pdf)

    @property
    def okf_bundle_dir(self) -> Path:
        """Standardverzeichnis des OKF-Bundles für PO-Wechsel.

        Returns:
            Path: OKF-Verzeichnis.
        """
        return self._path_setting("MCP_UNIVERSITY_OKF_BUNDLE_DIR", self.user.okf_bundle_dir)

    @property
    def student_mails_dir(self) -> Path:
        """Quellverzeichnis des zentralen E-Mail-Workflows.

        Returns:
            Path: StudentMails-Verzeichnis mit Inbox und SentItems.
        """
        return self._path_setting("MCP_UNIVERSITY_STUDENT_MAILS_DIR", self.user.student_mails_dir)

    @property
    def student_domains_path(self) -> Path:
        """Quelldatei für initial bekannte vollständige E-Mail-Adressen.

        Returns:
            Path: Pfad zu ``student_domains.md``.
        """
        return self._path_setting(
            "MCP_UNIVERSITY_STUDENT_DOMAINS_PATH",
            self.user.student_domains_path,
        )

    @property
    def data_dir(self) -> Path:
        """Gibt den Pfad zum Datenverzeichnis zurück.

        Returns:
            Path: Datenverzeichnis.
        """
        return self.config_dir.parent / "data"

    @property
    def log_path(self) -> Path:
        """Gibt den Pfad zum Log-Verzeichnis zurück.

        Returns:
            Path: Log-Pfad.
        """
        return self.data_dir / "logs"

    @property
    def th_personal_path(self) -> Path:
        """Gibt den Pfad zur TH-Personal-Datenbank zurück.

        Returns:
            Path: DB-Pfad.
        """
        return self.data_dir / "metadata" / "th_personal.db"

    @property
    def sqlite_path(self) -> Path:
        """Gibt den Pfad zur SQLite-Datenbank zurück.

        Returns:
            Path: DB-Pfad.
        """
        return self.data_dir / "metadata" / "university.db"

    @property
    def qdrant_path(self) -> Path:
        """Gibt den Pfad zum Qdrant-Index zurück.

        Returns:
            Path: Index-Pfad.
        """
        return self.data_dir / "indexes" / "qdrant"

    @property
    def offline(self) -> bool:
        """Prüft, ob das System im Offline-Modus betrieben wird.

        Wird über die Umgebungsvariable 'MCP_UNIVERSITY_OFFLINE' gesteuert.
        Falls True, werden auch HF_HUB_OFFLINE und TRANSFORMERS_OFFLINE gesetzt.

        Returns:
            bool: True, wenn Offline-Modus aktiv.
        """
        is_offline = os.environ.get("MCP_UNIVERSITY_OFFLINE", "0").lower() in ("1", "true", "yes")
        if is_offline:
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TRANSFORMERS_OFFLINE"] = "1"
        return is_offline

def get_config() -> Config:
    """Singleton-ähnlicher Zugriff auf die Systemkonfiguration.

    Returns:
        Config: Die aktuelle Konfiguration.
    """
    return Config()
