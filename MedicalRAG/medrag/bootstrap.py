"""组合根：仅此处知道具体组件实现。"""
from .config import Settings
from .store import Store

def build_library_service(settings=None, reindex=False):
    from .answering import ConversationalGenerator
    from .service import MedicalService
    from .embedding import BGEEncoder
    from .retrieval import HybridRetriever
    settings = settings or Settings.from_env()
    store = Store(settings.data_dir / "medical.sqlite3")
    encoder = BGEEncoder(settings.model_path)
    if reindex:
        # 重编码现有片段，保留上传文档与会话，不先删除现有索引。
        import json
        import numpy as np
        with store.connect() as db:
            rows = db.execute("SELECT id,payload FROM chunks ORDER BY id").fetchall()
        if rows:
            payloads = [json.loads(row[1]) for row in rows]
            vectors = encoder.encode([p["title"] + "；" + p["section"] + "；" + p["text"] for p in payloads])
            with store.lock, store.connect() as db:
                db.executemany("UPDATE chunks SET vector=?,fingerprint=? WHERE id=?",
                               [(np.asarray(v, dtype=np.float32).tobytes(), encoder.fingerprint, row[0])
                                for row, v in zip(rows, vectors)])
    retriever = HybridRetriever(store, encoder)
    service = MedicalService(settings, store, encoder, retriever,
                             ConversationalGenerator(settings.llm_url, settings.llm_model, settings.llm_timeout))
    service.import_builtin()
    return service

def build_service(settings=None, reindex=False):
    from .chat import ChatService
    from .local_model import LocalChatGenerator
    from .search import TavilySearch
    settings = settings or Settings.from_env()
    service = ChatService(settings, Store(settings.data_dir / "medical.sqlite3"),
                          LocalChatGenerator(settings),
                          TavilySearch(settings.tavily_api_key, settings.search_timeout,
                                       settings.search_results, settings.search_proxy),
                          lambda: build_library_service(settings, reindex))
    if reindex:
        service.get_library()
    return service
