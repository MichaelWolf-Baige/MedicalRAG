"""组件之间仅传递数据类型，通过 Protocol 支持替换与测试注入。"""
from dataclasses import dataclass, field
from typing import Protocol
import numpy as np

@dataclass
class Page:
    page_number: int
    text: str
    metadata: dict = field(default_factory=dict)

@dataclass
class Chunk:
    chunk_id: int
    text: str
    source_page: int
    source_file: str = ""

@dataclass(frozen=True)
class Segment:
    id: str
    document_id: str
    title: str
    section: str
    text: str
    source_url: str = ""
    page: int = 1

@dataclass(frozen=True)
class Evidence:
    segment: Segment
    score: float
    dense_score: float

class Encoder(Protocol):
    fingerprint: str
    def encode(self, texts: list[str], query: bool = False) -> np.ndarray: ...

class Retriever(Protocol):
    def search(self, query: str, top_k: int = 3, topic: str = "") -> list[Evidence]: ...

class Generator(Protocol):
    def available(self) -> bool: ...
    def fallback(self, evidence: list[Evidence], reason: str = "") -> dict: ...
    def generate(self, question: str, evidence: list[Evidence], history=()) -> dict: ...
    def general(self, question: str, history=()) -> dict: ...
