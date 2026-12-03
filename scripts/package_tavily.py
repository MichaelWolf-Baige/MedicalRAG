"""独立发布新版，保留旧 ZIP；仅收录白名单文件，不包含用户数据。"""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]

def main():
    names = ["app.py", "README.md", "使用说明.txt", ".env.example", "requirements.txt", "requirements-lock.txt",
             "requirements-chat.txt", "requirements-dev.txt", "setup.bat", "start.bat", "diagnose.bat", "配置联网搜索.bat",
             "docs/07-知识库来源.md", "docs/10-Tavily新版说明.md", "docs/architecture/tavily.html", "docs/architecture/Tavily架构与流程.pdf"]
    names += ["scripts/" + name for name in ["install.ps1", "doctor.py", "run.py", "stop_demo.ps1",
              "prepare.py", "download_embedding.py", "configure_search.py", "check_tavily.py", "check_streaming.py", "package_tavily.py"]]
    for directory in ["medrag", "web", "data/knowledge", "data/sources", "examples", "tests"]:
        names.extend(path.relative_to(ROOT).as_posix() for path in (ROOT/directory).rglob("*")
                     if path.is_file() and "__pycache__" not in path.parts and path.suffix not in {".pyc", ".log"}
                     and path.name != "test_release.py")
    names = sorted(set(names))
    manifest = {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in names}
    target = ROOT / "dist/知医-Tavily对话版-Windows.zip"
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            archive.write(ROOT/name, "MedicalRAG/" + name)
        archive.writestr("MedicalRAG/MANIFEST.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    with zipfile.ZipFile(target) as archive:
        assert archive.testzip() is None
        for name, digest in manifest.items():
            assert hashlib.sha256(archive.read("MedicalRAG/" + name)).hexdigest() == digest
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".sha256.txt").write_text(digest + "  " + target.name + "\n", encoding="utf-8")
    print(json.dumps(dict(path=str(target), bytes=target.stat().st_size, files=len(names), sha256=digest), ensure_ascii=False))

if __name__ == "__main__":
    main()
