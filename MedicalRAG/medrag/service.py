"""用例编排层：路由 → 上下文消解 → 检索 → 证据门槛 → 生成 → 会话。"""
import hashlib
import json
import time
import uuid
import threading
from dataclasses import asdict
from pathlib import Path
from .ingestion import make_segments, parse_upload
from .policy import route, resolve_question, DISCLAIMER, section_hints

class MedicalService:
    def __init__(self, settings, store, encoder, retriever, generator):
        self.settings, self.store, self.encoder = settings, store, encoder
        self.retriever, self.generator = retriever, generator
        self.mutation_lock = threading.RLock()
        self.session_locks = [threading.Lock() for _ in range(64)]
        self.generation_slots = threading.BoundedSemaphore(1)

    def ingest(self, doc, sections, force=False):
        with self.mutation_lock:
            duplicate = self.store.has_digest(doc["digest"])
            if duplicate and not force:
                return {"document_id": duplicate, "duplicate": True}
            segments = make_segments(doc["id"], doc["title"], sections, doc.get("source_url", ""))
            if not segments:
                raise ValueError("文档没有可索引的内容。")
            vectors = self.encoder.encode([s.title + "；" + s.section + "；" + s.text for s in segments])
            self.store.upsert(doc, segments, vectors, self.encoder.fingerprint)
            self.retriever.reload()
            return {"document_id": doc["id"], "duplicate": False, "chunks": len(segments)}

    def import_builtin(self, force=False):
        results = []
        for path in sorted((self.settings.data_dir / "knowledge").glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            doc = {k: v for k, v in data.items() if k != "sections"}
            doc["digest"] = hashlib.sha256(json.dumps(data["sections"], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            doc["builtin"] = True
            results.append(self.ingest(doc, data["sections"], force))
        return results

    def upload(self, filename, content):
        if len(content) > self.settings.max_upload_bytes:
            raise ValueError("文件超过 5 MB 限制。")
        sections = parse_upload(filename, content)
        digest = hashlib.sha256(content).hexdigest()
        # 上传资料只能进入医学科普范围，规则无法替代人工内容审核。
        text = "\n".join(s["text"] for s in sections)
        if route(text).route == "boundary":
            raise ValueError("资料包含诊疗决策或指令性内容，请仅上传医学科普材料。")
        if not any(w in text for w in ("健康", "疾病", "医院", "门诊", "医学", "预防", "血压", "糖尿病", "流感", "哮喘")):
            raise ValueError("未识别到医疗健康科普内容。")
        title = Path(filename.replace("\\", "/")).name[:100]
        return self.ingest({"id": "upload-" + digest[:16], "title": title, "digest": digest,
                            "source_url": "", "publisher": "用户上传 · 未经医学审核", "builtin": False},
                           sections)

    def ask(self, question, session_id=None, mode="auto"):
        sid = session_id or str(uuid.uuid4())
        with self.session_locks[hash(sid) % len(self.session_locks)]:
            return self._ask(question.strip(), sid, mode)

    def _ask(self, question, sid, mode):
        start = time.perf_counter()
        history = self.store.turns(sid)
        decision = route(question, history)
        query, topic = resolve_question(question, history) if decision.route == "retrieve" else (question, "")
        result = {"session_id": sid, "question": question, "resolved_question": query, "topic": topic,
                  "route": decision.route, "mode": "policy", "answer": decision.message,
                  "citations": [], "points": [], "trace": [], "notice": "", "disclaimer": DISCLAIMER}
        result["trace"].append({"step": "边界判断", "detail": decision.route})
        if decision.route in {"general", "social"}:
            result["disclaimer"] = ""
        if decision.route == "general":
            if not self.generation_slots.acquire(blocking=False):
                result.update(mode="unavailable", answer="本地模型正在处理其他问题，请稍后重试。")
            else:
                try:
                    result.update(self.generator.general(question, history=history))
                finally:
                    self.generation_slots.release()
            result["trace"].append({"step": "通用对话", "detail": "传递最近对话；未检索医疗知识库，无医疗引用"})
        if decision.route == "retrieve":
            result["retrieval_question"] = query.split("；追问：")[0]
            result["trace"].append({"step": "上下文解析", "detail": query})
            evidence = self.retriever.search(query, top_k=3, topic=topic)
            # 不把融合分当置信概率；余弦阈值只是经验拒答门槛。
            evidence = [e for e in evidence if e.dense_score >= self.settings.min_similarity
                        and route(e.segment.text).route != "boundary"]
            hints = section_hints(query)
            focused = [e for e in evidence if any(h in e.segment.section for h in hints)]
            if focused:
                evidence = focused
            result["trace"].append({"step": "知识库检索", "detail": f"BGE + BM25 · {len(evidence)} 条通过门槛"})
            if not evidence:
                result.update(route="insufficient", mode="policy", topic="",
                              answer="当前知识库没有足够的相关依据，我无法可靠回答。请换一个科普问题，或补充相关资料。")
            else:
                if mode == "extractive":
                    generated = self.generator.fallback(evidence)
                elif not self.generation_slots.acquire(blocking=False):
                    generated = self.generator.fallback(evidence, "本地模型正在处理其他问题，本次展示知识库原文摘录。")
                else:
                    try:
                        generated = self.generator.generate(query, evidence, history=history)
                    finally:
                        self.generation_slots.release()
                if generated.get("insufficient") and focused and topic and max(e.dense_score for e in focused) >= .6:
                    generated = self.generator.fallback(
                        evidence, "模型未选出答案；已展示与问题对应章节的原文，请结合引用核对。")
                result.update(generated)
                if not generated.get("answer"):
                    result["answer"] = "根据知识库中的资料：\n\n" + "\n\n".join(
                        p["quote"] + f" [{p['citation']}]" for p in generated["points"])
                result["citations"] = [dict(asdict(e.segment), number=i+1, score=e.score, dense_score=e.dense_score)
                                       for i, e in enumerate(evidence)]
                result["trace"].append({"step": "回答与检查", "detail": "基于资料生成；检查引用编号和数字，语义请核对原文" if generated["mode"] == "grounded" else "原文摘录"})
                if generated.get("insufficient"):
                    result.update(route="insufficient", topic="", citations=[], answer="检索到的资料不足以直接回答这个问题，我无法可靠回答。请补充相关科普资料。")
        result["elapsed_ms"] = round((time.perf_counter() - start) * 1000)
        self.store.save_turn(sid, result)
        return result
