"""双击启动：已运行则打开页面；新服务成功绑定后自动打开浏览器。"""
import os,socket,sys,webbrowser
from pathlib import Path
import requests
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from medrag.launcher import run_server
from medrag.config import UI_REVISION, load_env

def main():
    load_env()
    port=int(os.getenv("MEDRAG_PORT","8000"))
    url=f"http://127.0.0.1:{port}"
    try:
        response=requests.get(url+"/api/health",timeout=2)
        if response.ok and response.json().get("chat_backend")=="tavily-local-v2":
            print("Existing Medical RAG service:",url)
            webbrowser.open(url + "/?v=" + UI_REVISION)
            return
    except (requests.RequestException,ValueError):
        pass
    with socket.socket() as sock:
        if sock.connect_ex(("127.0.0.1",port))==0:
            raise SystemExit(f"Port {port} is occupied. Set MEDRAG_PORT to another port.")
    run_server(open_browser=True)
if __name__=="__main__":main()
