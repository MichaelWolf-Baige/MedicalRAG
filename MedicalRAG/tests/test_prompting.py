from dataclasses import replace
from unittest.mock import Mock
import pytest
from fastapi.testclient import TestClient
from medrag.api import create_app
from medrag.chat import ChatService
from medrag.config import Settings
from medrag.local_model import LocalChatGenerator
from medrag.prompting import evidence_excerpt, evidence_records
from medrag.search import SearchResult, SearchSource
from medrag.store import Store

def test_excerpt_selects_relevant_late_text_within_budget():
    text = "网站导航以及无关内容。" * 60 + "目标问题的处理办法是记录触发条件。另一个处理办法是检查输入。"
    excerpt = evidence_excerpt(text, "目标问题的处理办法", 100)
    assert len(excerpt) <= 100
    assert "记录触发条件" in excerpt
    assert "检查输入" in excerpt

def test_evidence_budget_keeps_ids_and_original_sources():
    sources = [SearchSource("标题", "https://example.org/" + str(index), "很长的相关资料。" * 300) for index in range(5)]
    search = SearchResult("ok", "相关资料", sources)
    records = evidence_records(search, 1200)
    assert sum(len(record["snippet"]) for record in records) <= 1200
    assert [record["number"] for record in records] == [1, 2, 3, 4, 5]
    assert all(len(source.snippet) > 1200 for source in search.sources)
    assert evidence_records(SearchResult("empty"), 1200) == []

def test_prompt_keeps_full_history_and_current_request():
    settings = replace(Settings(), evidence_chars=500)
    generator = LocalChatGenerator(settings)
    history = [dict(question="请记住我叫小林", answer="你好，小林。"), dict(question="详细解释编程", answer="解释" * 2000)]
    search = SearchResult("ok", "编程", [SearchSource("来源", "https://example.org", "编程参考。" * 500)])
    messages = generator.messages("详细解释，并告诉我叫什么", history, search)
    assert messages[1]["content"] == history[0]["question"]
    assert messages[4]["content"] == history[1]["answer"]
    assert messages[-1]["content"] == "详细解释，并告诉我叫什么"
    assert settings.response_tokens == 2048

def test_sources_arrive_before_model_and_assets_are_not_cached(tmp_path):
    generator, search = Mock(), Mock()
    search.search.return_value = SearchResult("ok", "血压", [SearchSource("血压来源", "https://example.org", "血压参考资料")], "1条资料")
    events = []
    def respond(question, history, evidence, on_token):
        assert any(event["type"] == "sources" for event in events)
        on_token("回答[1]")
        return dict(answer="回答[1]", mode="web", points=[], notice="")
    generator.respond.side_effect = respond
    service = ChatService(Settings(), Store(tmp_path / "chat.sqlite3"), generator, search)
    service.ask("血压是什么", on_event=events.append)
    assert next(index for index, event in enumerate(events) if event["type"] == "sources") < next(index for index, event in enumerate(events) if event["type"] == "token")
    with TestClient(create_app(service)) as client:
        for path in ["/", "/static/app.js"]:
            response = client.get(path)
            assert response.status_code == 200
            assert response.headers["Cache-Control"] == "no-store"
        assert "app.js?v=" in client.get("/").text

@pytest.mark.parametrize("headers", [{"Sec-Fetch-Mode": "cors"}, {"User-Agent": "Mozilla/5.0"}])
def test_old_browser_is_rejected_before_starting_generation(tmp_path, headers):
    generator, search = Mock(), Mock()
    service = ChatService(Settings(), Store(tmp_path / "chat.sqlite3"), generator, search)
    with TestClient(create_app(service)) as client:
        response = client.post("/api/chat", json={"question": "新问题"}, headers=headers)
    assert response.status_code == 409
    assert "旧版页面" in response.json()["detail"]
    generator.respond.assert_not_called()
    search.search.assert_not_called()

def test_streaming_revision_matches_page_and_script(tmp_path):
    from medrag.config import UI_REVISION
    generator = Mock()
    generator.available.return_value = True
    service = ChatService(Settings(), Store(tmp_path / "chat.sqlite3"), generator, Mock())
    with TestClient(create_app(service)) as client:
        health = client.get("/api/health").json()
        assert health["chat_streaming"] and health["ui_revision"] == UI_REVISION
        assert "app.js?v=" + UI_REVISION in client.get("/").text
        assert UI_REVISION in client.get("/static/app.js").text
