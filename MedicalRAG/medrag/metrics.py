"""检索回归所需的两个指标；排序列表由调用方截取到 Top K。"""
def hit_rate(retrieved_ids, relevant_ids, top_k):
    return float(bool(set(retrieved_ids[:top_k]) & set(relevant_ids)))

def mrr(retrieved_ids, relevant_ids):
    for rank, chunk_id in enumerate(retrieved_ids, 1):
        if chunk_id in relevant_ids:
            return 1.0 / rank
    return 0.0
