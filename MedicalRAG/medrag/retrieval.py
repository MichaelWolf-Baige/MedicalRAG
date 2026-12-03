"""中文字词 BM25 + BGE 余弦召回，以 RRF 融合排序。"""
import math
import re
import threading
from collections import Counter
import numpy as np
from .contracts import Evidence
from .policy import section_hints

def tokens(text):
    words = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", text.lower())
    return [t for word in words for t in ([word] if not re.search(r"[\u4e00-\u9fff]", word)
                                          else [word[i:i+2] for i in range(len(word)-1)])]

class HybridRetriever:
    def __init__(self, store, encoder):
        self.store, self.encoder = store, encoder
        self.lock = threading.RLock()
        self.reload()

    def reload(self):
        rows = self.store.load(self.encoder.fingerprint)
        with self.lock:
            self.segments = [r[0] for r in rows]
            self.matrix = np.stack([r[1] for r in rows]) if rows else np.empty((0, 0))
            self.counts = [Counter(tokens(s.title + " " + s.section + " " + s.text)) for s in self.segments]
            self.lengths = [sum(c.values()) for c in self.counts]
            self.avglen = sum(self.lengths) / max(len(rows), 1)
            df = Counter(t for c in self.counts for t in c)
            self.idf = {t: math.log(1 + (len(rows)-n+.5)/(n+.5)) for t, n in df.items()}

    def search(self, query, top_k=3, topic=""):
        vector = self.encoder.encode([query], query=True)[0]
        with self.lock:
            if not self.segments:
                return []
            dense = self.matrix @ vector
            qtokens = set(tokens(query))
            bm25 = np.array([sum(self.idf.get(t, 0) * c[t] * 2.5 /
                (c[t] + 1.5 * (.25 + .75 * length / max(self.avglen, 1)))
                for t in qtokens if c[t]) for c, length in zip(self.counts, self.lengths)])
            candidates = list(range(len(self.segments)))
            # 明确主题时限制到同一来源主题；用户文档仍可凭正文匹配进入候选。
            if topic:
                relevant = [i for i in candidates if topic in self.segments[i].title
                            or topic in self.segments[i].text]
                if relevant:
                    candidates = relevant
            rank_dense = sorted(candidates, key=lambda i: float(dense[i]), reverse=True)[:30]
            rank_sparse = sorted([i for i in candidates if bm25[i] > 0],
                                 key=lambda i: float(bm25[i]), reverse=True)[:30]
            scores = Counter()
            for ranking in (rank_dense, rank_sparse):
                for rank, idx in enumerate(ranking, 1):
                    scores[idx] += 1 / (60 + rank)
            # 面向科普问法的轻量章节重排；仅调整已召回且向量相关的片段。
            intent_sections = section_hints(query)
            for idx in scores:
                if dense[idx] >= .5 and any(h in self.segments[idx].section for h in intent_sections):
                    scores[idx] += .006
            ranked = sorted(scores, key=lambda i: scores[i], reverse=True)
            return [Evidence(self.segments[i], round(scores[i], 6), round(float(dense[i]), 4))
                    for i in ranked[:top_k]]
