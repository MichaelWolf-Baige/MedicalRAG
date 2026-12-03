"""运行配置只在组合根读取；业务模块不访问环境变量。"""
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI_REVISION = "20261110-stream3"

def load_env(path=ROOT / ".env"):
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, separator, value = line.strip().partition("=")
            if separator and key.startswith(("MEDRAG_", "TAVILY_")):
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))

@dataclass(frozen=True)
class Settings:
    root: Path = ROOT
    data_dir: Path = ROOT / "data"
    model_path: Path = ROOT / "models/bge-small-zh-v1.5"
    llm_url: str = "http://127.0.0.1:11434"
    llm_model: str = "qwen3.5:4b"
    llm_timeout: float = 300
    generation_timeout: float = 600
    min_similarity: float = 0.48
    max_upload_bytes: int = 5 * 1024 * 1024
    search_timeout: int = 12
    search_results: int = 5
    search_proxy: str = ""
    tavily_api_key: str = field(default="", repr=False)
    context_chars: int = 24000
    context_tokens: int = 16384
    response_tokens: int = 2048
    evidence_chars: int = 1200

    @classmethod
    def from_env(cls):
        load_env()
        return cls(
            data_dir=Path(os.getenv("MEDRAG_DATA_DIR", str(ROOT / "data"))).resolve(),
            model_path=Path(os.getenv("MEDRAG_EMBEDDING_PATH", str(ROOT / "models/bge-small-zh-v1.5"))).resolve(),
            llm_url=os.getenv("MEDRAG_LLM_URL", "http://127.0.0.1:11434").rstrip("/"),
            llm_model=os.getenv("MEDRAG_LLM_MODEL", "qwen3.5:4b"),
            llm_timeout=float(os.getenv("MEDRAG_LLM_TIMEOUT", "300")),
            generation_timeout=max(30, float(os.getenv("MEDRAG_GENERATION_TIMEOUT", "600"))),
            search_timeout=max(2, min(30, int(os.getenv("MEDRAG_SEARCH_TIMEOUT", "12")))),
            search_results=max(1, min(8, int(os.getenv("MEDRAG_SEARCH_RESULTS", "5")))),
            search_proxy=os.getenv("MEDRAG_SEARCH_PROXY", ""),
            tavily_api_key=os.getenv("TAVILY_API_KEY", "").strip(),
            context_chars=max(4000, min(32000, int(os.getenv("MEDRAG_CONTEXT_CHARS", "24000")))),
            context_tokens=max(8192, int(os.getenv("MEDRAG_CONTEXT_TOKENS", "16384"))),
            response_tokens=max(256, int(os.getenv("MEDRAG_RESPONSE_TOKENS", "2048"))),
            evidence_chars=max(400, min(12000, int(os.getenv("MEDRAG_EVIDENCE_CHARS", "1200")))),
        )
