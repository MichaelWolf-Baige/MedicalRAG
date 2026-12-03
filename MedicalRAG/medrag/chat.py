"""通用对话用例：可选联网增强，搜索失败不阻断模型生成。"""
import threading
import time
import uuid
from dataclasses import asdict
from .search import SearchProvider, SearchResult
from .search_policy import decide_search, relevant_sources

class ChatService:
    def __init__(self, settings, store, generator, search: SearchProvider, library_factory=None):
        self.settings, self.store, self.generator, self.search = settings, store, generator, search
        self.library_factory, self.library = library_factory, None
        self.library_lock = threading.Lock()
        self.session_locks = [threading.Lock() for _ in range(64)]
        self.generation_slots = threading.BoundedSemaphore(1)

    def get_library(self):
        with self.library_lock:
            if self.library is None:
                try:
                    self.library = self.library_factory()
                except (ImportError, OSError, RuntimeError) as exc:
                    raise ValueError("本地资料库组件未就绪，请运行 setup.bat -WithLibrary 后重试。") from exc
            return self.library

    def upload(self, filename, content):
        return self.get_library().upload(filename, content)

    def import_builtin(self, force=False):
        return self.get_library().import_builtin(force)

    def ask(self, question, session_id=None, mode="auto", on_event=None):
        sid = session_id or str(uuid.uuid4())
        if mode == "extractive":
            return self.get_library().ask(question, sid, mode)
        with self.session_locks[hash(sid) % len(self.session_locks)]:
            return self._ask(question.strip(), sid, mode, on_event)

    def _ask(self, question, sid, mode, on_event=None):
        started = time.perf_counter()
        if on_event:
            on_event(dict(type="session", session_id=sid))
        history = self.store.turns(sid)
        result = dict(session_id=sid, question=question, resolved_question=question, topic="",
                      route="general", mode="general", answer="", citations=[], points=[], trace=[],
                      notice="", disclaimer="")
        if not self.generation_slots.acquire(blocking=False):
            result.update(mode="unavailable", answer="本地模型正在处理其他问题，请稍后重试。")
            result["search"] = asdict(SearchResult("skipped", detail="模型忙碌，本次未进行搜索。"))
        else:
            try:
                decision = decide_search(question, mode)
                query = decision.query
                if on_event:
                    on_event(dict(type="status", detail="正在搜索参考资料…" if query else "正在连接本地模型…"))
                search = relevant_sources(query, self.search.search(query)) if query else SearchResult("skipped", detail=decision.reason)
                result["search"] = asdict(search)
                result["resolved_question"] = query or question
                result["trace"] = [dict(step="检索决策", detail=decision.reason),
                                   dict(step="对话上下文", detail=f"读取最近 {len(history)} 轮，仅供模型回答使用；搜索词只取当前问题。"),
                                   dict(step="Tavily 搜索" if query else "本地对话", detail=search.detail)]
                if on_event:
                    on_event(dict(type="sources", search=asdict(search), resolved_question=query or question))
                    on_event(dict(type="status", detail=search.detail + " 本地模型正在读取上下文，随后逐步显示回答。"))
                    generated = self.generator.respond(question, history, search,
                        on_token=lambda text: on_event(dict(type="token", text=text)))
                else:
                    generated = self.generator.respond(question, history, search)
                result.update(generated)
                result["route"] = "web" if search.sources else "general"
                result["citations"] = [dict(number=index, title=source.title, source_url=source.url,
                                             text=source.snippet, section="Tavily 网页参考", page=1,
                                             document_id="", kind="web", searched_at=search.searched_at)
                                       for index, source in enumerate(search.sources, 1)]
                result["notice"] = " ".join(filter(None, [search.detail if search.status != "ok" else "参考内容为搜索摘要，可打开来源核对全文。", result.get("notice")]))
                result["trace"].append(dict(step="本地模型生成", detail="当前问题 + 连续对话 + 本次搜索状态及摘要；无结果仍生成回答。"))
            finally:
                self.generation_slots.release()
        result["elapsed_ms"] = round((time.perf_counter() - started) * 1000)
        if result["mode"] != "unavailable":
            self.store.save_turn(sid, result)
        return result
