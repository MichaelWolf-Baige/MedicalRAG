"""从本地知识快照建立或修复向量索引。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from medrag.bootstrap import build_library_service as build_service
if __name__ == "__main__":
    service = build_service(reindex="--reindex" in sys.argv)
    for doc in service.store.documents():
        print(doc["title"], doc["chunk_count"])
