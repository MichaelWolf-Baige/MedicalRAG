"""Tavily 官方搜索 API 适配器；搜索失败不阻断本地对话。"""
import json
import os
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Protocol
from urllib.parse import urlsplit
import requests

@dataclass(frozen=True)
class SearchSource:
    title: str
    url: str
    snippet: str

@dataclass(frozen=True)
class SearchResult:
    status: str
    query: str = ""
    sources: list[SearchSource] = field(default_factory=list)
    detail: str = ""
    searched_at: str = ""

class SearchProvider(Protocol):
    def search(self, query: str) -> SearchResult: ...

class TavilySearch:
    def __init__(self, api_key="", timeout=12, max_results=5, proxy=""):
        self.api_key = api_key.strip()
        self.timeout, self.max_results, self.proxy = timeout, max_results, proxy

    def search(self, query):
        timestamp = datetime.now(timezone.utc).isoformat()
        if not self.api_key:
            return SearchResult("not_configured", query, detail="尚未配置 Tavily API Key，本次由本地模型回答。请运行配置联网搜索.bat。", searched_at=timestamp)
        payload = dict(query=query, api_key=self.api_key, timeout=self.timeout,
                       max_results=self.max_results, proxy=self.proxy)
        try:
            completed = subprocess.run(
                [sys.executable, "-m", "medrag.search"], input=json.dumps(payload),
                capture_output=True, text=True, encoding="utf-8", timeout=self.timeout + 3,
                cwd=os.path.dirname(os.path.dirname(__file__)),
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if completed.returncode:
                return SearchResult("error", query, detail="搜索组件未能运行，继续使用本地模型。", searched_at=timestamp)
            data = json.loads(completed.stdout)
            sources = [SearchSource(**source) for source in data.pop("sources", [])]
            return SearchResult(query=query, sources=sources, searched_at=timestamp, **data)
        except subprocess.TimeoutExpired:
            return SearchResult("timeout", query, detail="Tavily 搜索超时，未获得联网依据。", searched_at=timestamp)
        except (OSError, ValueError, TypeError, KeyError):
            return SearchResult("error", query, detail="搜索组件响应异常，未获得联网依据。", searched_at=timestamp)

def fetch(payload):
    if not str(payload.get("api_key") or "").strip():
        return dict(status="not_configured", detail="尚未配置 Tavily API Key，本次由本地模型回答。")
    try:
        with requests.Session() as client:
            if payload.get("proxy"):
                client.trust_env = False
                client.proxies.update(http=payload["proxy"], https=payload["proxy"])
            response = client.post("https://api.tavily.com/search",
                headers={"Authorization": "Bearer " + payload["api_key"]},
                json=dict(query=payload["query"], topic="general", search_depth="basic",
                          max_results=payload["max_results"], include_answer=False,
                          include_raw_content=False, auto_parameters=False),
                timeout=(min(3, payload["timeout"]), payload["timeout"]), allow_redirects=False)
            if response.status_code in {401, 403}:
                return dict(status="auth_error", detail="Tavily 密钥无效或没有访问权限，请重新配置 API Key。")
            if response.status_code in {432, 433}:
                return dict(status="quota_exceeded", detail="Tavily 当前额度不足，请在控制台检查额度；本次使用本地模型。")
            if response.status_code == 429:
                return dict(status="rate_limited", detail="Tavily 请求过于频繁，请稍后再试；本次使用本地模型。")
            if response.status_code != 200:
                return dict(status="unavailable", detail=f"Tavily 返回 HTTP {response.status_code}，本次未获得联网依据。")
            data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            return dict(status="error", detail="Tavily 响应格式异常，本次未获得联网依据。")
        sources, seen = [], set()
        for row in data["results"]:
            if not isinstance(row, dict):
                continue
            url = str(row.get("url") or "").strip()
            parts = urlsplit(url)
            text = str(row.get("content") or "").strip()
            if parts.scheme not in {"https", "http"} or not parts.hostname or parts.username or not text or url in seen:
                continue
            seen.add(url)
            sources.append(asdict(SearchSource(str(row.get("title") or parts.hostname)[:250], url, text[:1600])))
            if len(sources) >= payload["max_results"]:
                break
        return dict(status="ok" if sources else "empty", sources=sources,
                    detail=f"Tavily 返回 {len(sources)} 条网页参考内容。" if sources else "本次搜索没有返回可用内容。")
    except requests.Timeout:
        return dict(status="timeout", detail="Tavily 搜索超时，未获得联网依据。")
    except requests.RequestException:
        return dict(status="unavailable", detail="无法连接 Tavily，请检查网络或搜索代理；本次使用本地模型。")
    except (ValueError, TypeError, KeyError):
        return dict(status="error", detail="Tavily 响应格式异常，本次未获得联网依据。")

if __name__ == "__main__":
    try:
        result = fetch(json.loads(sys.stdin.read()))
    except Exception:
        result = dict(status="error", detail="搜索组件异常，未获得联网依据。")
    print(json.dumps(result, ensure_ascii=True))
