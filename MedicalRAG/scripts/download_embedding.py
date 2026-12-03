"""首次部署显式下载嵌入模型；日常启动完全离线。"""
from pathlib import Path
from huggingface_hub import snapshot_download
if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    snapshot_download("BAAI/bge-small-zh-v1.5", local_dir=root / "models/bge-small-zh-v1.5",
                      ignore_patterns=["*.onnx", "onnx/*", "openvino/*", "pytorch_model.bin"])
