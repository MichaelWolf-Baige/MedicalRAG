"""文档解析与句子分块，使用项目自己的轻量数据契约。"""
import hashlib
import re
from pathlib import Path
from .contracts import Page, Chunk, Segment

class SentenceChunker:
    """修复原实现重复句定位错误，并对超长单句设置硬上限。"""
    def __init__(self, chunk_size=420, overlap=70):
        if chunk_size < 32 or not 0 <= overlap < chunk_size:
            raise ValueError("分块参数不合法")
        self.chunk_size, self.overlap = chunk_size, overlap

    def chunk(self, pages):
        result = []
        for page in pages:
            sentences = re.split(r"(?<=[。！？；\n])", page.text)
            pieces = [s[i:i+self.chunk_size] for s in sentences if s.strip()
                      for i in range(0, len(s), self.chunk_size)]
            current = []
            for sentence in pieces:
                if sum(map(len, current)) + len(sentence) > self.chunk_size:
                    if current:
                        result.append(Chunk(len(result), "".join(current).strip(), page.page_number,
                                            page.metadata.get("source_file", "")))
                    tail = []
                    for previous in reversed(current):
                        if sum(map(len, tail)) + len(previous) > self.overlap:
                            break
                        tail.insert(0, previous)
                    current = tail
                    while current and sum(map(len, current)) + len(sentence) > self.chunk_size:
                        current.pop(0)
                current.append(sentence)
            if current:
                result.append(Chunk(len(result), "".join(current).strip(), page.page_number,
                                    page.metadata.get("source_file", "")))
        return [c for c in result if c.text]

def make_segments(document_id, title, sections, source_url=""):
    segments = []
    for ordinal, section in enumerate(sections):
        page = section.get("page", 1)
        for chunk in SentenceChunker().chunk([Page(page, section["text"])]):
            cid = hashlib.sha256(f"{document_id}:{ordinal}:{chunk.chunk_id}:{chunk.text}".encode()).hexdigest()[:24]
            segments.append(Segment(cid, document_id, title, section["heading"], chunk.text, source_url, page))
    return segments

def parse_upload(filename: str, content: bytes):
    suffix = Path(filename).suffix.lower()
    if suffix in {".txt", ".md"}:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("文本请保存为 UTF-8 编码后上传。") from exc
        sections = [{"heading": "正文", "text": text, "page": 1}]
    elif suffix == ".pdf":
        import fitz
        try:
            with fitz.open(stream=content, filetype="pdf") as pdf:
                if pdf.needs_pass:
                    raise ValueError("暂不支持加密 PDF。")
                if len(pdf) > 100:
                    raise ValueError("单个 PDF 最多 100 页。")
                sections = [{"heading": f"第 {i+1} 页", "text": p.get_text(), "page": i+1}
                            for i, p in enumerate(pdf)]
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("无法解析 PDF，请检查文件是否损坏。") from exc
    else:
        raise ValueError("仅支持 PDF、TXT、Markdown。")
    sections = [s for s in sections if s["text"].strip()]
    if not sections:
        raise ValueError("没有可提取文字；扫描 PDF 请先进行 OCR。")
    if sum(len(s["text"]) for s in sections) > 120000:
        raise ValueError("文档文本过长，请拆分为小于 12 万字的文件。")
    return sections
