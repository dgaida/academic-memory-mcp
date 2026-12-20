import os
from pathlib import Path
from okf.config import OKFConfig
from okf.pipeline import run_okf_pipeline
from mcp_university.config import get_config

def main():
    """Main execution entrypoint for generating OKF bundles from PDFs.

    This function sets up configuration directories and invokes the full
    OKF processing pipeline.
    """
    # Use environment variables or local fallback to ensure it runs correctly anywhere.
    # We will fallback to "D:/TH_Koeln/PAV/okf" if no other directory is specified to remain backward-compatible,
    # but we will default to "./okf" in the config class or allow overriding it.
    okf_dir = os.getenv("OKF_DIR")
    if not okf_dir:
        # Check if we are running in the original path or locally
        if Path("D:/TH_Koeln/PAV/okf").exists():
            okf_dir = "D:/TH_Koeln/PAV/okf"
        else:
            okf_dir = "./okf"

    pdf_dir = os.getenv("PDF_DIR")
    if not pdf_dir:
        pdf_dir = str(Path(okf_dir) / ".." / "Memory")

    application_config = get_config()
    config = OKFConfig(
        okf_dir=okf_dir,
        pdf_dir=pdf_dir,
        spec_file=os.getenv("OKF_SPEC_FILE", "config/SPEC.md"),
        secrets_file=os.getenv("OKF_SECRETS_FILE", "config/secrets.env"),
        api_choice=os.getenv("OKF_API_CHOICE", application_config.okf.provider),
        llm=os.getenv("OKF_LLM", application_config.okf.model),
        fallback_model=os.getenv("OKF_FALLBACK_MODEL", application_config.okf.fallback_model),
        ollama_host=os.getenv("OKF_OLLAMA_HOST", application_config.okf.base_url),
        temperature=application_config.okf.temperature,
        max_tokens=application_config.okf.max_tokens,
        invalid_response_retries=application_config.okf.invalid_response_retries,
    )

    print("Running OKF generation pipeline...")
    print(f"OKF directory: {config.okf_dir}")
    print(f"PDF directory: {config.pdf_dir}")

    run_okf_pipeline(config)
    print("OKF Generation Pipeline completed successfully.")

if __name__ == "__main__":
    main()
