"""仅在成功绑定端口后登记 PID，避免启动失败覆盖活动服务记录。"""
import os
import threading
import webbrowser
import uvicorn
from .config import ROOT, UI_REVISION, load_env

def run_server(open_browser=False):
    load_env()
    port=int(os.getenv("MEDRAG_PORT","8000"))
    server=uvicorn.Server(uvicorn.Config("medrag.api:create_app",factory=True,host="127.0.0.1",
                                       port=port,log_level="info"))
    finished=threading.Event()
    pid_file=ROOT/"artifacts/server.pid"
    def after_binding():
        while not finished.wait(.2):
            if server.started:
                pid_file.parent.mkdir(exist_ok=True)
                pid_file.write_text(str(os.getpid()),encoding="ascii")
                if open_browser:
                    webbrowser.open(f"http://127.0.0.1:{port}/?v={UI_REVISION}")
                return
    threading.Thread(target=after_binding,daemon=True).start()
    try:
        server.run()
    finally:
        finished.set()
        if pid_file.exists() and pid_file.read_text(encoding="ascii").strip()==str(os.getpid()):
            pid_file.unlink()
