"""流式生成、长回答、取消和异常分支回归。"""
import json
import threading
from dataclasses import replace
from unittest.mock import MagicMock, Mock, patch
import requests
from fastapi.testclient import TestClient
from medrag.api import create_app
from medrag.chat import ChatService
from medrag.config import Settings
from medrag.local_model import LocalChatGenerator
from medrag.search import SearchResult
from medrag.store import Store
from medrag.streaming import chat_events

def client_with_stream(events):
    client = MagicMock()
    client.__enter__.return_value = client
    client.post.return_value.iter_lines.return_value = events
    return client

def frame(text="", done=False):
    return json.dumps(dict(message=dict(content=text), done=done)).encode()

def test_generation_can_exceed_90_seconds_while_tokens_arrive():
    client = client_with_stream([frame("第一段"), frame("第二段", True)])
    generator = LocalChatGenerator(Settings())
    received = []
    with patch.object(generator, "client", return_value=client), patch("medrag.local_model.time.monotonic", side_effect=[0, 100, 130]):
        result = generator.respond("长问题", [], SearchResult("skipped"), received.append)
    assert result["answer"] == "第一段第二段" and not result["partial"]
    assert received == ["第一段", "第二段"]
    assert client.post.call_args.kwargs["json"]["stream"] is True
    assert client.post.call_args.kwargs["stream"] is True
    client.post.return_value.close.assert_called_once()

def test_idle_timeout_preserves_received_text():
    def events():
        yield frame("已有内容")
        raise requests.ReadTimeout()
    client = client_with_stream(events())
    generator = LocalChatGenerator(Settings())
    with patch.object(generator, "client", return_value=client):
        result = generator.respond("问题", [], SearchResult("skipped"))
    assert result["answer"] == "已有内容" and result["partial"]
    assert result["error_code"] == "model_timeout"
    assert "部分回答" in result["notice"]

def test_total_budget_stops_continuous_generation():
    client = client_with_stream([frame("已生成"), frame("不应输出")])
    generator = LocalChatGenerator(replace(Settings(), generation_timeout=30))
    with patch.object(generator, "client", return_value=client), patch("medrag.local_model.time.monotonic", side_effect=[0, 1, 31]):
        result = generator.respond("问题", [], SearchResult("skipped"))
    assert result["answer"] == "已生成" and result["error_code"] == "generation_timeout"

def test_missing_model_is_distinct_from_timeout():
    client = client_with_stream([])
    response = requests.Response()
    response.status_code = 404
    client.post.return_value.raise_for_status.side_effect = requests.HTTPError(response=response)
    generator = LocalChatGenerator(Settings())
    with patch.object(generator, "client", return_value=client):
        result = generator.respond("问题", [], SearchResult("skipped"))
    assert result["error_code"] == "model_missing" and result["mode"] == "unavailable"

def test_http_stream_delivers_tokens_and_persists_final_answer(tmp_path):
    generator = Mock()
    def respond(question, history, search, on_token):
        on_token("你好")
        on_token("，世界")
        return dict(answer="你好，世界", mode="general", points=[], notice="")
    generator.respond.side_effect = respond
    service = ChatService(Settings(), Store(tmp_path / "chat.sqlite3"), generator, Mock())
    with TestClient(create_app(service)) as client:
        response = client.post("/api/chat/stream", json=dict(question="你好", mode="local"))
        assert response.status_code == 200
        events = [json.loads(line) for line in response.text.splitlines()]
        assert [event["text"] for event in events if event["type"] == "token"] == ["你好", "，世界"]
        final = events[-1]["result"]
        assert events[-1]["type"] == "done" and final["answer"] == "你好，世界"
        assert service.store.turns(final["session_id"])[0]["answer"] == "你好，世界"
        assert client.post("/api/chat/stream", json=dict(question=" ")).status_code == 422

def test_client_disconnect_releases_generation_slot(tmp_path):
    proceed, finished = threading.Event(), threading.Event()
    generator = Mock()
    def respond(question, history, search, on_token):
        try:
            on_token("第一部分")
            assert proceed.wait(3)
            on_token("不应发送")
        finally:
            finished.set()
    generator.respond.side_effect = respond
    service = ChatService(Settings(), Store(tmp_path / "chat.sqlite3"), generator, Mock())
    events = chat_events(service, "你好", None, "local")
    sid = None
    for line in events:
        event = json.loads(line)
        if event["type"] == "session":
            sid = event["session_id"]
        if event["type"] == "token":
            break
    events.close()
    proceed.set()
    assert finished.wait(3)
    assert service.generation_slots.acquire(timeout=3)
    service.generation_slots.release()
    assert service.store.turns(sid) == []
