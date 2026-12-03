"""覆盖跨症状追问、明确新主题及无关资料隔离。"""
from unittest.mock import Mock
import pytest
from medrag.chat import ChatService
from medrag.config import Settings
from medrag.search import SearchResult, SearchSource
from medrag.search_policy import decide_search, relevant_sources
from medrag.store import Store

@pytest.mark.parametrize("question", [
    "这两者结合有可能是什么原因", "这两者结合有可能是什么原因或者症状", "这两个症状一起考虑呢", "这两个病症有什么共同点", "你还记得我叫什么吗", "这两者有关系吗", "它们有联系吗", "那怎么解决？", "那有哪些风险因素？",
    "能再详细一点吗", "用一句话概括刚才的诱因", "结合前面说的情况综合分析一下", "帮我写一段介绍", "我叫小林", "你好", "你是谁", "不用联网，解释偏头痛"
])
def test_context_and_conversation_do_not_trigger_search(question):
    decision = decide_search(question, "auto")
    assert decision.query == "" and decision.reason

@pytest.mark.parametrize("mode", ["auto", "web"])
@pytest.mark.parametrize("question", ["偏头痛是什么原因", "那喉咙痛呢？", "喉咙痛是为什么，不是刺痛，跟季节变换有关系吗", "偏头痛和喉咙痛同时出现有什么原因", "请查询最新的偏头痛研究", "什么是RAG"])
def test_explicit_new_topic_searches_only_current_input(question, mode):
    assert decide_search(question, mode).query == question

@pytest.mark.parametrize("mode", ["auto", "web"])
def test_two_symptom_synthesis_uses_history_without_search(tmp_path, mode):
    generator, search = Mock(), Mock()
    generator.respond.return_value = dict(answer="先前的回答", mode="general", points=[], notice="")
    search.search.return_value = SearchResult("empty")
    service = ChatService(Settings(), Store(tmp_path / "chat.sqlite3"), generator, search)
    first = service.ask("偏头痛是什么原因")
    service.ask("喉咙痛是什么原因", first["session_id"])
    search.search.reset_mock()
    final = service.ask("这两者结合有可能是什么原因或者症状", first["session_id"], mode)
    search.search.assert_not_called()
    assert final["search"]["status"] == "skipped" and final["citations"] == []
    history = generator.respond.call_args.args[1]
    assert [turn["question"] for turn in history] == ["偏头痛是什么原因", "喉咙痛是什么原因"]
    assert generator.respond.call_args.args[2].sources == []

@pytest.mark.parametrize("status", ["empty", "timeout", "not_configured", "auth_error"])
def test_filter_keeps_search_failure_status(status):
    result = SearchResult(status, "偏头痛")
    assert relevant_sources("偏头痛", result) is result

def test_irrelevant_content_never_reaches_model_or_citations(tmp_path):
    generator, search = Mock(), Mock()
    generator.respond.return_value = dict(answer="根据已有知识回答", mode="general", points=[], notice="")
    search.search.return_value = SearchResult("ok", "偏头痛是什么原因", [SearchSource("汽车异响的原因", "https://example.org/car", "分析出现异响的原因与解决办法。")])
    service = ChatService(Settings(), Store(tmp_path / "chat.sqlite3"), generator, search)
    events = []
    final = service.ask("偏头痛是什么原因", on_event=events.append)
    assert generator.respond.call_args.args[2].sources == []
    assert generator.respond.call_args.args[2].status == "irrelevant"
    assert final["route"] == "general" and final["citations"] == []
    assert next(event for event in events if event["type"] == "sources")["search"]["sources"] == []

def test_partial_filter_keeps_reference_numbers_consistent(tmp_path):
    generator, search = Mock(), Mock()
    generator.respond.return_value = dict(answer="参考[1]", mode="web", points=[], notice="")
    irrelevant = SearchSource("手机使用说明", "https://example.org/phone", "设备联网说明。")
    relevant = SearchSource("喉咙痛科普", "https://example.org/throat", "喉咙痛的常见原因及就医提示。")
    original = SearchResult("ok", "喉咙痛是什么原因", [irrelevant, relevant])
    search.search.return_value = original
    service = ChatService(Settings(), Store(tmp_path / "chat.sqlite3"), generator, search)
    final = service.ask("喉咙痛是什么原因")
    assert generator.respond.call_args.args[2].sources == [relevant]
    assert len(final["citations"]) == 1 and final["citations"][0]["number"] == 1
    assert final["citations"][0]["source_url"] == relevant.url
    assert original.sources == [irrelevant, relevant]
