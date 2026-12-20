import os
from pathlib import Path
from dotenv import load_dotenv
from llm_client import LLMClient

# Configurable directories
DEFAULT_OKF_DIR = Path("./okf")
DEFAULT_PDF_DIR = DEFAULT_OKF_DIR / ".." / "Memory"
DEFAULT_SPEC_FILE = Path("config/SPEC.md")
DEFAULT_SECRETS_FILE = Path("config/secrets.env")

class OKFConfig:
    """Configuration class for the OKF package."""

    def __init__(
        self,
        okf_dir: Path | str | None = None,
        pdf_dir: Path | str | None = None,
        spec_file: Path | str | None = None,
        secrets_file: Path | str | None = None,
        api_choice: str | None = None,
        llm: str | None = None,
        fallback_model: str | None = None,
        ollama_host: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        invalid_response_retries: int | None = None,
    ) -> None:
        """Initialize the OKF configuration.

        Args:
            okf_dir: Target directory of the generated OKF bundle.
            pdf_dir: Source directory containing the Memory PDFs.
            spec_file: Path to the OKF specification.
            secrets_file: Optional environment/secrets file.
            api_choice: LLM provider. Defaults to ``OKF_API_CHOICE`` or KI Connect.
            llm: Model name. Defaults to ``OKF_LLM`` or GPT-5.6 Sol.
            fallback_model: Same-provider model used after a quota error.
            ollama_host: Ollama endpoint. Defaults to ``OKF_OLLAMA_HOST`` when set.
            temperature: Sampling temperature for OKF extraction.
            max_tokens: Maximum completion budget, including reasoning tokens.
            invalid_response_retries: Retries for empty or malformed JSON responses.

        Returns:
            None
        """
        self.okf_dir = Path(okf_dir or os.getenv("OKF_DIR", DEFAULT_OKF_DIR)).resolve()
        self.pdf_dir = Path(pdf_dir or os.getenv("PDF_DIR", DEFAULT_PDF_DIR)).resolve()
        self.spec_file = Path(spec_file or os.getenv("OKF_SPEC_FILE", DEFAULT_SPEC_FILE)).resolve()
        self.secrets_file = Path(secrets_file or os.getenv("OKF_SECRETS_FILE", DEFAULT_SECRETS_FILE)).resolve()

        self.document_dir = self.okf_dir / "documents"
        self.concept_dir = self.okf_dir / "concepts"
        self.entity_dir = self.okf_dir / "entities"
        self.definition_dir = self.okf_dir / "definitions"
        self.table_dir = self.okf_dir / "tables"

        # Load environment secrets
        if self.secrets_file.exists():
            load_dotenv(self.secrets_file)
        else:
            load_dotenv()

        # LLM Client setup
        self.api_choice = api_choice or os.getenv("OKF_API_CHOICE", "kiconnect")
        self.llm = llm or os.getenv("OKF_LLM", "openai-gpt-5.6-sol")
        self.fallback_model = fallback_model or os.getenv("OKF_FALLBACK_MODEL", "gemma4:31b-it")
        self.ollama_host = ollama_host or os.getenv("OKF_OLLAMA_HOST")
        self.temperature = float(
            temperature if temperature is not None else os.getenv("OKF_TEMPERATURE", "1")
        )
        self.max_tokens = int(max_tokens if max_tokens is not None else os.getenv("OKF_MAX_TOKENS", "8192"))
        self.invalid_response_retries = int(
            invalid_response_retries
            if invalid_response_retries is not None
            else os.getenv("OKF_INVALID_RESPONSE_RETRIES", "1")
        )
        self._client = None

    def switch_to_fallback_model(self) -> bool:
        """Switch the OKF client to its configured fallback model.

        Returns:
            bool: True when a different fallback model was configured.
        """
        if not self.fallback_model or self.fallback_model == self.llm:
            return False
        self.llm = self.fallback_model
        self._client = None
        return True

    @property
    def client(self) -> LLMClient:
        """Get or initialize the LLM client.

        Returns:
            LLMClient: Configured client for knowledge extraction.
        """
        if self._client is None:
            self._client = LLMClient(
                api_choice=self.api_choice,
                llm=self.llm,
                ollama_host=self.ollama_host,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                secrets_path=str(self.secrets_file),
            )
        return self._client
