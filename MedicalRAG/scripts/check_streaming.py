"""真实 Tavily + 长回答流式验收；使用临时数据库，不改用户会话。"""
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
    report = dict(checked_at=datetime.now(timezone.utc).isoformat(), browser_errors=[])
    session = requests.Session()
    session.trust_env = False
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="zhiyi-stream-") as directory:
        environment = dict(os.environ, MEDRAG_DATA_DIR=directory, PYTHONUTF8="1")
        with (Path(directory) / "server.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen([sys.executable, "-m", "uvicorn", "medrag.api:create_app", "--factory",
                "--host", "127.0.0.1", "--port", str(port)], cwd=ROOT, env=environment, stdout=log, stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            url = f"http://127.0.0.1:{port}"
            try:
                for attempt in range(100):
                    try:
                        health = session.get(url + "/api/health", timeout=3)
                        if health.ok:
                            break
                    except requests.RequestException:
                        pass
                    time.sleep(.2)
                else:
                    raise RuntimeError("Temporary service unavailable")
                report["health"] = health.json()
                started = time.monotonic()
                last_update = started
                first_token = None
                token_events = 0
                final = None
                question = "请详细解释检索增强生成（RAG）的工作流程，分成8点，每点约100字，最后举一个医疗科普问答的例子。请结合联网资料并给出引用，总体不少于800字。"
                with session.post(url + "/api/chat/stream", json=dict(question=question, mode="web"),
                                  stream=True, timeout=(5, 120)) as response:
                    response.raise_for_status()
                    for line in response.iter_lines(chunk_size=1):
                        if not line:
                            continue
                        event = json.loads(line)
                        elapsed = time.monotonic() - started
                        if event["type"] == "token":
                            token_events += 1
                            if first_token is None:
                                first_token = elapsed
                                print("First visible model token:", round(elapsed, 2), "seconds", flush=True)
                        elif event["type"] == "status":
                            print(event["detail"], flush=True)
                        elif event["type"] == "done":
                            final = event["result"]
                            break
                        elif event["type"] == "error":
                            raise RuntimeError(event["detail"])
                        if time.monotonic() - last_update >= 25:
                            print("Still streaming:", round(elapsed, 1), "seconds, chunks:", token_events, flush=True)
                            last_update = time.monotonic()
                assert final and final["mode"] == "web" and final["search"]["status"] == "ok"
                assert not final.get("partial") and token_events > 1 and final["citations"]
                report.update(first_token_seconds=round(first_token, 3), elapsed_seconds=round(time.monotonic()-started, 3),
                              token_events=token_events, turn=final, search_verified=True)
                sid = final["session_id"]
                assert session.get(url + "/api/sessions/" + sid).json()["turns"][0]["answer"] == final["answer"]
                from playwright.sync_api import sync_playwright
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(channel="msedge", headless=True)
                    page = browser.new_page(viewport=dict(width=1440, height=960))
                    page.on("pageerror", lambda error: report["browser_errors"].append(str(error)))
                    page.goto(url)
                    page.evaluate("sid => localStorage.setItem('zhiyi-session', sid)", sid)
                    page.reload()
                    page.locator(".turn").first.wait_for(timeout=15000)
                    assert page.locator(".source-card").count() > 0
                    page.locator("#mode").select_option("local")
                    page.locator("#question").fill("请写20条关于学习的建议，每条两句话。")
                    page.locator("#send").click()
                    page.wait_for_function("document.querySelector('.stream-turn .answer-body')?.textContent.length > 0", timeout=110000)
                    assert page.locator("#stop").is_visible()
                    page.screenshot(path=str(ROOT / "artifacts/streaming-progress.png"), full_page=True)
                    page.locator("#stop").click()
                    page.locator("#stop").wait_for(state="hidden", timeout=10000)
                    assert "已停止" in page.locator(".stream-turn .answer-notice").inner_text()
                    page.set_viewport_size(dict(width=390, height=844))
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                    page.screenshot(path=str(ROOT / "artifacts/streaming-mobile.png"), full_page=True)
                    browser.close()
                time.sleep(1)
                assert len(session.get(url + "/api/sessions/" + sid).json()["turns"]) == 1
                report["browser_streaming_and_cancel"] = not report["browser_errors"]
                report["passed"] = report["browser_streaming_and_cancel"]
            finally:
                if process.poll() is None:
                    if os.name == "nt":
                        subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    else:
                        process.terminate()
                process.wait(timeout=15)
                session.close()
    (ROOT / "artifacts/streaming-live-check.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key:value for key,value in report.items() if key not in {"turn", "health"}}, ensure_ascii=False))

if __name__ == "__main__":
    main()
