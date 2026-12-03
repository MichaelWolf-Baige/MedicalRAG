"""检查发布包的本地运行条件，不修改配置或下载任何内容。"""
import argparse
import importlib.util
import json
import os
import struct
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from medrag.config import load_env
load_env()

def inspect():
    checks = []
    def record(name, passed, detail, required=True):
        checks.append({"name": name, "passed": bool(passed), "detail": detail, "required": required})
    record("Python", (3, 10) <= sys.version_info[:2] < (3, 13) and struct.calcsize("P") == 8, sys.version.split()[0])
    for module in ["fastapi", "uvicorn", "multipart", "numpy", "requests"]:
        record(module, importlib.util.find_spec(module) is not None, "Python dependency")
    model_path = Path(os.getenv("MEDRAG_EMBEDDING_PATH", ROOT / "models/bge-small-zh-v1.5"))
    needed = ["config.json", "modules.json", "tokenizer_config.json", "model.safetensors", "1_Pooling/config.json"]
    missing = [name for name in needed if not (model_path / name).is_file()]
    record("BGE (optional library)", not missing, "Missing: " + ", ".join(missing) if missing else str(model_path), required=False)
    data_path = Path(os.getenv("MEDRAG_DATA_DIR", ROOT / "data"))
    count = len(list((data_path / "knowledge").glob("*.json")))
    record("Knowledge (optional library)", count >= 8, f"{count} bundled documents", required=False)
    url = os.getenv("MEDRAG_LLM_URL", "http://127.0.0.1:11434").rstrip("/")
    model = os.getenv("MEDRAG_LLM_MODEL", "qwen3.5:4b")
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if urllib.parse.urlparse(url).hostname in {"127.0.0.1", "localhost", "::1"} else urllib.request.build_opener()
        with opener.open(url + "/api/tags", timeout=3) as response:
            models = json.load(response).get("models", [])
        record("Ollama model", any(item.get("name") == model for item in models), model, required=False)
    except Exception as exc:
        record("Ollama model", False, f"{url}: {type(exc).__name__}", required=False)
    model_ready = checks[-1]["passed"]
    record("Tavily API Key (optional for local chat)", bool(os.getenv("TAVILY_API_KEY", "").strip()), "Configured (not validated)" if os.getenv("TAVILY_API_KEY", "").strip() else "Run 配置联网搜索.bat", required=False)
    ready = all(check["passed"] for check in checks if check["required"])
    full = ready and model_ready
    return {"status": "ready" if full else "needs_model" if ready else "needs_setup", "checks": checks}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-missing-model", "--allow-extractive", dest="allow_missing_model", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = inspect()
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for check in result["checks"]:
            print(("[OK] " if check["passed"] else "[MISSING] ") + check["name"] + ": " + check["detail"])
        print("Status:", result["status"])
        print("Run setup.bat to install missing components. All conversations need the Ollama model. Tavily availability is checked per search.")
    return 0 if result["status"] == "ready" or args.allow_missing_model and result["status"] == "needs_model" else 1

if __name__ == "__main__":
    raise SystemExit(main())
