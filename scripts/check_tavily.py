"""真实 HTTP、Tavily、Ollama 和浏览器检查，使用独立临时会话数据库。"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
import requests

ROOT = Path(__file__).resolve().parents[1]

def main():
    session = requests.Session()
    session.trust_env = False
    report = dict(checked_at=datetime.now(timezone.utc).isoformat(), cases=[], errors=[])
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="zhiyi-tavily-") as directory:
        environment = dict(os.environ, MEDRAG_DATA_DIR=directory, PYTHONUTF8="1")
        with open(Path(directory) / "server.log", "w", encoding="utf-8") as log:
            process = subprocess.Popen([sys.executable, "-m", "uvicorn", "medrag.api:create_app", "--factory",
                                        "--host", "127.0.0.1", "--port", str(port)],
                                       cwd=ROOT, env=environment, stdout=log, stderr=log,
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            url = f"http://127.0.0.1:{port}"
            try:
                for attempt in range(100):
                    if process.poll() is not None:
                        raise RuntimeError("Temporary server exited")
                    try:
                        response = session.get(url + "/api/health", timeout=3)
                        if response.ok:
                            report["health"] = response.json()
                            break
                    except requests.RequestException:
                        pass
                    time.sleep(.2)
                else:
                    raise RuntimeError("Server startup timed out")
                sid = None
                questions = [
                    ("记住我叫小林，我的项目叫海棠。只回复已记住。", "local"),
                    ("我的名字和项目名分别是什么？", "local"),
                    ("高血压是什么意思？请用两句话解释。", "web"),
                    ("换个话题，帮我写一句鼓励学习的话，带上我的名字。", "local")]
                for question, mode in questions:
                    response = session.post(url + "/api/chat", json=dict(question=question, mode=mode, session_id=sid), timeout=630)
                    response.raise_for_status()
                    turn = response.json()
                    sid = turn["session_id"]
                    report["cases"].append(turn)
                    print(json.dumps(dict(question=question, mode=turn["mode"], search=turn["search"]["status"],
                                          answer=turn["answer"][:300]), ensure_ascii=False), flush=True)
                report["model_answers"] = all(turn["mode"] != "unavailable" for turn in report["cases"])
                report["context_recalled"] = all(word in report["cases"][1]["answer"] for word in ["小林", "海棠"])
                report["cross_topic_recalled"] = "小林" in report["cases"][3]["answer"]
                report["real_tavily_status"] = report["cases"][2]["search"]["status"]
                restored = session.get(url + "/api/sessions/" + sid, timeout=5).json()
                report["session_restored"] = len(restored["turns"]) == 4
                try:
                    from playwright.sync_api import sync_playwright
                    with sync_playwright() as playwright:
                        browser = playwright.chromium.launch(channel="msedge", headless=True)
                        page = browser.new_page(viewport=dict(width=1440, height=960))
                        page.on("pageerror", lambda error: report["errors"].append(str(error)))
                        page.goto(url)
                        page.evaluate("sid => localStorage.setItem('zhiyi-session', sid)", sid)
                        page.reload()
                        page.locator(".turn").nth(3).wait_for(timeout=15000)
                        assert page.locator("#mode option").count() == 3
                        page.screenshot(path=str(ROOT / "artifacts/tavily-desktop.png"), full_page=True)
                        page.set_viewport_size(dict(width=390, height=844))
                        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
                        page.screenshot(path=str(ROOT / "artifacts/tavily-mobile.png"), full_page=True)
                        page.locator("#new-chat").click()
                        assert page.locator(".turn").count() == 0
                        report["browser"] = dict(passed=not report["errors"], restored_turns=4, modes=3)
                        browser.close()
                except ImportError:
                    report["browser"] = dict(skipped="playwright not installed")
            finally:
                if os.name == "nt" and process.poll() is None:
                    subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                    process.wait(timeout=15)
                elif process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
    report["search_verified"] = report["real_tavily_status"] == "ok"
    report["passed"] = all(report.get(key, False) for key in ["model_answers", "context_recalled", "cross_topic_recalled", "session_restored"])
    target = ROOT / "artifacts/tavily-live-check.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Report:", target, "Tavily:", report["real_tavily_status"], "chat passed:", report["passed"])
    return 0 if report["passed"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
