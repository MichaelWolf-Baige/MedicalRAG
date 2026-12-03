# 「知医」MedicalRAG · 端侧医疗 RAG 与动态联网智能问答系统

基于 **Ollama（端侧大模型）、BM25 + BGE 混合检索、RRF 重排、Tavily 实时联网搜索与 SQLite** 的本地化医疗智能问答应用，面向医学科普与日常健康咨询场景，支持本地离线知识库问答、动态联网查证、SSE 流式输出与多轮会话持久化。

---

## 界面与全流程实测演示

以下截图与动图均由本地启动真实服务并调用 Ollama 端侧模型（`qwen2.5:7b`）实时运行录制，完整覆盖 **检索增强溯源、动态检索路由、新主题切换检索、本地知识库管理** 等核心能力。

### 1. 智能检索增强与证据溯源（`4 条参考证据`）
提问明确医学主题时，路由自动触发检索并将筛选后的摘要送入端侧模型生成，右侧实时展示带编号的权威来源卡片与原文摘录：

![知医检索增强与证据溯源](docs/images/chat_ui.png)

### 2. 全流程功能导览动图
依次展示：**初始就绪工作台 → 高血压主题触发检索与证据溯源 → 上下文追问自动跳过搜索 → 切换糖尿病新主题重新触发检索 → 8 份本地知识库管理**：

![知医全流程导览动图](docs/images/walkthrough.gif)

<details>
<summary>点击展开：动态路由跳过搜索、新主题检索、本地知识库与系统架构全景图</summary>

#### 动态检索路由：上下文追问自动跳过搜索（`5.21 秒` 快速作答）
![动态路由跳过搜索](docs/images/chat_multiturn.png)

#### 多轮会话切换新主题：自动重新触发糖尿病主题检索
![切换新主题重新检索](docs/images/chat_new_topic.png)

#### 本地知识库管理（`8 份科普资料 / 66 个可检索片段`）
![本地知识库管理](docs/images/library.png)

#### 系统路由与检索架构全景图
![知医架构与检索流程](docs/images/architecture.png)

</details>

---

## 核心特性

| 模块 | 核心能力 |
| --- | --- |
| **混合检索与重排** | 自研中文二元组 **BM25 + BGE 向量**双路召回，结合 **RRF（倒数排名融合）**与科普章节意图重排，自建评测集检索命中率（Hit Rate）提升至 **83%** |
| **动态检索路由** | 轻量规则路由（`search_policy.py`）自动区分日常交流、多轮上下文追问与明确新医学主题，避免含糊代词触发无效搜索 |
| **端侧提速与降噪** | 基于本地 `qwen3.5:4b` 模型 + 12 轮上下文窗口；对 Tavily 返回的 5 条来源做 **1200 字符原文摘录预算截断**，兼顾响应速度与信噪比 |
| **流式交互与容错** | `/api/chat/stream` SSE 流式输出、支持主动停止生成、空闲/总时长双超时控制，中断时保留已生成内容并自动落库恢复 |
| **安全与合规边界** | 密钥仅存本地 `.env`（不入库、不进日志），内置联网降级与医学免责声明边界，无密钥时仍可正常使用纯本地对话 |
| **自动化验证** | 完整 `pytest` 单元测试与集成回归测试，提供 `check_tavily.py` 真实链路验收与 `package_tavily.py` 一键打包脚本 |

---

## 系统架构

应用采用分层解耦设计，`bootstrap.py` 统一完成依赖装配，将 HTTP 接口、检索策略路由、本地模型推理、联网检索与持久化存储清晰隔离。

| 层次 | 核心技术 / 模块 | 职责 |
| --- | --- | --- |
| **Web 前端** | Vanilla JS / HTML / CSS（`web/`） | 实时流式对话界面、来源面板展示、停止生成与历史会话恢复 |
| **服务与接口** | `medrag/api.py`, `chat.py`, `streaming.py` | HTTP 与 SSE 流式接口、会话调度、超时与中断保护 |
| **检索路由** | `medrag/search_policy.py`, `policy.py` | 检索触发决策、主题相关性初筛、章节意图提示与安全策略 |
| **混合检索** | `medrag/retrieval.py`, `embedding.py` | 中文二元组 BM25 + BGE 余弦相似度双路召回与 RRF 融合重排 |
| **联网搜索** | `medrag/search.py`（Tavily API） | 实时医学主题检索、摘要截断与来源结构化返回 |
| **端侧推理** | `medrag/local_model.py`（Ollama） | 本地 `qwen3.5:4b` 流式生成与多轮上下文预算管理 |
| **本地存储** | `medrag/store.py`（SQLite） | 知识片段、向量指纹、多轮会话与来源记录持久化 |

```mermaid
flowchart TD
    UI[Web 实时对话界面] --> API["HTTP / SSE 接口 (api.py)"]
    API --> Chat["对话用例编排 (chat.py)"]
    Chat --> Policy["检索策略路由 (search_policy.py)"]
    Policy -->|日常交流 / 上下文追问| LLM["Ollama 端侧模型 (qwen3.5:4b)"]
    Policy -->|本地知识库检索| Hybrid["BM25 + BGE 双路召回 & RRF 重排"]
    Policy -->|新主题联网查证| Tavily["Tavily 实时搜索 & 1200 字符摘录预算"]
    Hybrid --> Prompt["Prompt 组装与上下文预算"]
    Tavily --> Prompt
    Prompt --> LLM
    LLM -->|SSE 流式输出| UI
    Chat --> DB[(SQLite 会话与知识库)]
```

---

## 核心技术原理

1. **双路混合召回与 RRF 融合（`medrag/retrieval.py`）**
   - 对中文文本切分二元组（Bigram）计算 BM25 稀疏得分，同时通过 BGE 向量矩阵乘法计算稠密余弦相似度；
   - 分别取 Top-30 候选，通过倒数排名融合公式 $\text{score}(d) = \sum \frac{1}{60 + \text{rank}(d)}$ 合并排序，并对向量高相关且命中科普章节意图的片段施加轻量加权。
2. **动态检索路由与抗代词污染（`medrag/search_policy.py`）**
   - 例如前两轮分别咨询“偏头痛”和“喉咙痛”，第三轮追问“这两者结合有可能是什么原因”时，路由直接交由本地模型结合上文推理，避免拿含糊代词“这两者”触发低质量联网搜索；新明确主题则自动触发 Tavily 检索。
3. **摘录预算控制与流式容错**
   - 仅将筛选后的原文摘录（默认 5 条来源、总预算 `MEDRAG_EVIDENCE_CHARS=1200` 字符）送入本地模型，避免长上下文拖慢端侧首字延迟（TTFT），同时前端来源面板完整保留原始摘要与链接。

---

## 快速开始

### 1. 环境准备
```powershell
# 克隆仓库并安装依赖
git clone https://github.com/MichaelWolf-Baige/MedicalRAG.git
cd MedicalRAG
.\setup.bat
```

### 2. 配置联网搜索（可选）
- 复制 `.env.example` 为 `.env` 并填入 `TAVILY_API_KEY`，或直接运行 `配置联网搜索.bat` 完成校验与写入；
- 未配置密钥时系统自动降级为纯本地对话模式。

### 3. 启动服务
```powershell
.\start.bat
```
支持选择 **智能对话 / 联网优先 / 仅本地对话** 三种运行模式。

---

## 开发与自动化验证

```powershell
# 运行全量单元与集成测试
.\.venv\Scripts\python.exe -m pytest tests -q

# 运行真实搜索、对话与前端链路检查
.\.venv\Scripts\python.exe scripts/check_tavily.py

# 一键打包 Windows 交付版
.\.venv\Scripts\python.exe scripts/package_tavily.py
```

> **免责声明**：本项目仅用于人工智能检索增强与端侧工程技术研究，医学科普回答不能替代专业临床诊疗。
