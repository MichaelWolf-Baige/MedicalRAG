"""为模型选择有界原文摘录；原始搜索摘要仍保留供用户核对。"""
import re

def query_terms(text):
    terms = set(re.findall(r"[a-z0-9]{2,}", text.lower()))
    for phrase in re.findall(r"[\u4e00-\u9fff]+", text):
        terms.update(phrase[index:index + 2] for index in range(len(phrase) - 1))
    return terms

def evidence_excerpt(text, query, limit):
    cleaned = re.sub(r"[ \t]+", " ", text).strip()
    if len(cleaned) <= limit:
        return cleaned
    fragments = []
    for sentence in re.split(r"(?<=[。！？.!?])|\n+", cleaned):
        sentence = sentence.strip()
        fragments.extend(sentence[offset:offset + 160] for offset in range(0, len(sentence), 160))
    terms = query_terms(query)
    ranked = sorted(range(len(fragments)), key=lambda index: (-len(terms & query_terms(fragments[index])), index))
    selected = {}
    remaining = limit
    for index in ranked:
        separator_cost = 1 if selected else 0
        if remaining <= separator_cost:
            break
        excerpt = fragments[index][:remaining - separator_cost]
        selected[index] = excerpt
        remaining -= len(excerpt) + separator_cost
    return "…".join(selected[index] for index in sorted(selected))

def evidence_records(search, budget):
    records = []
    remaining = budget
    for index, source in enumerate(search.sources, 1):
        limit = remaining // (len(search.sources) - index + 1)
        excerpt = evidence_excerpt(source.snippet, search.query, limit)
        remaining -= len(excerpt)
        records.append(dict(number=index, title=source.title[:60], snippet=excerpt))
    return records
