"""本地 BGE 编码器，无网络下载的隐式副作用。"""
import hashlib
import threading
import numpy as np

class BGEEncoder:
    def __init__(self, model_path):
        if not (model_path / "config.json").exists():
            raise RuntimeError("缺少向量模型，请先运行 scripts/download_embedding.py。")
        from sentence_transformers import SentenceTransformer
        import torch
        torch.set_num_threads(min(4, torch.get_num_threads()))
        self.model = SentenceTransformer(str(model_path), local_files_only=True, device="cpu")
        self.lock = threading.Lock()
        signature = (model_path / "config.json").read_bytes()
        for name in ("model.safetensors", "pytorch_model.bin"):
            path = model_path / name
            if path.exists():
                signature += f"{name}:{path.stat().st_size}:{path.stat().st_mtime_ns}".encode()
                break
        self.fingerprint = "bge:" + hashlib.sha256(signature).hexdigest()[:16]

    def encode(self, texts, query=False):
        if query:
            texts = ["为这个句子生成表示以用于检索相关文章：" + t for t in texts]
        with self.lock:
            return np.asarray(self.model.encode(texts, normalize_embeddings=True, batch_size=16,
                                               show_progress_bar=False), dtype=np.float32)
