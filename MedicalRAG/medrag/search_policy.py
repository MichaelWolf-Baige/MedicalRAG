"""按当前输入决定检索，并剔除缺少主题匹配的网页；不调用额外模型。"""
import re
from dataclasses import dataclass, replace
from .prompting import query_terms

REFERENCE = r"这(?:两|几|三|些|个|种)?(?:者|个|种|项)?|那(?:两|几|三|个|种)|两者|二者|它们?|上述|上文|前面|上面|刚才|之前|\b(?:both|these|those|them|above)\b"
ANALYSIS = r"结合|综合|一起|同时|关联|联系|比较|对比|总结|归纳|概括|分析|判断|共同点|区别|差别|关系|\b(?:compare|combine|summarize)\b"
LOOKUP = r"搜索|搜一下|搜一搜|查一下|查找|查询|查资料|查证|核实|上网|联网|最新|实时|\b(?:search|lookup|latest)\b"
NOISE = (
    "有什么关系", "有没有关系", "有关系", "什么原因", "为什么", "是什么", "有什么", "有哪些", "有没有", "有可能",
    "怎么解决", "怎么处理", "怎么理解", "怎么预防", "怎么办", "怎么办才好", "如何", "怎么", "什么", "原因", "导致", "引起",
    "可能", "是否", "需要注意", "注意事项", "风险因素", "解决", "处理", "预防", "治疗", "缓解", "方法", "办法", "建议",
    "一起", "同时出现", "同时", "结合", "综合", "关联", "联系", "比较", "对比", "总结", "归纳", "分析", "判断",
    "这两者", "那两种", "这两种", "两者", "二者", "这些", "这个", "这种", "那种", "那个", "它们", "上述", "上文", "前面", "上面", "刚才", "之前",
    "症状", "病症", "两个", "两种", "共同点", "区别", "差别", "关系", "等于几", "你好", "您好", "情况", "问题", "内容", "回答", "说的", "提到的", "说说", "用一句话", "概括", "严重", "要紧", "展开", "详细一点", "简单一点", "详细", "继续", "解释", "介绍", "告诉我",
    "请帮我", "帮我", "麻烦", "请问", "请", "咨询", "医生", "能不能", "可不可以", "可以", "能再", "能否", "再", "一下", "一点", "现在", "最新", "相关", "关于", "资料", "研究进展",
    "搜索", "搜一下", "搜一搜", "查询", "查一下", "查找", "查资料", "查证", "核实", "上网", "联网", "不是", "还是", "还有", "以及", "或者", "然后", "那么", "那", "这", "它", "我", "的", "是", "和", "与", "跟", "吗", "呢", "啊", "吧"
)
NOISE_PATTERN = re.compile("|".join(re.escape(word) for word in sorted(NOISE, key=len, reverse=True)))
ENGLISH_NOISE = {"what", "why", "how", "do", "does", "is", "are", "the", "a", "an", "and", "or", "of", "in", "to", "it", "this", "that", "these", "those", "them", "both", "please", "can", "could", "would", "you", "tell", "me", "explain", "compare", "combine", "cause", "causes", "search", "for", "latest"}

@dataclass(frozen=True)
class SearchDecision:
    query: str
    reason: str

def topic_groups(question):
    text = NOISE_PATTERN.sub(" ", question.lower())
    groups = []
    for phrase in re.findall(r"[\u4e00-\u9fff]+|[a-z][a-z0-9_+#.-]*", text):
        if phrase in ENGLISH_NOISE:
            continue
        terms = query_terms(phrase)
        if terms:
            groups.append(terms)
    return groups

def decide_search(question, mode):
    question = question.strip()
    if mode == "local" or re.search(r"不要(?:再)?(?:联网|搜索)|不用(?:联网|搜索|查)|不需要(?:联网|搜索)|别(?:联网|搜索)", question):
        return SearchDecision("", "本次按要求直接使用本地模型回答，不联网。")
    if re.fullmatch(r"[你好您好嗨哈喽谢谢再见早晚安！!。，,\s]+", question) or re.fullmatch(r"(?:你是谁|你能做什么|在吗|好的|明白了|知道了|我叫.{1,20})[。！？!?]*", question) or re.search(r"(?:记得|知道)我叫|我的名字|我叫什么", question):
        return SearchDecision("", "本轮为日常对话，无需搜索。")
    explicit_lookup = mode == "web" or bool(re.search(LOOKUP, question, re.I))
    if not explicit_lookup and re.search(REFERENCE, question, re.I) and re.search(ANALYSIS, question, re.I):
        return SearchDecision("", "本轮是结合上文分析或比较，直接使用对话上下文，不重新搜索。")
    if not explicit_lookup and re.match(r"^(?:请帮我|请|帮我|麻烦)?(?:写|改写|润色|翻译|编写|生成|总结|归纳|整理|计算|算一下|解释这段|分析这段)", question):
        return SearchDecision("", "本轮为写作、整理或计算请求，由本地模型直接完成。")
    if not topic_groups(question):
        return SearchDecision("", "当前输入缺少独立检索主题，结合已有对话回答；需要联网查证时请写明具体主题。")
    return SearchDecision(question[:450], "当前问题包含明确主题，仅按本次输入搜索，不拼接历史。")

def relevant_sources(question, result):
    if result.status != "ok" or not result.sources:
        return result
    groups = topic_groups(question)
    primary = groups[0] if groups else set()
    required = max(1, min(3, (len(primary) + 2) // 3))
    kept = [source for source in result.sources if len(primary & query_terms(source.title + " " + source.snippet)) >= required]
    discarded = len(result.sources) - len(kept)
    if not kept:
        return replace(result, status="irrelevant", sources=[], detail=f"返回的 {len(result.sources)} 条结果未匹配当前主题，已全部排除；本次结合上下文和模型知识回答。")
    detail = f"按当前主题保留 {len(kept)} 条参考，排除 {discarded} 条不匹配结果。关键词匹配不等于事实核实。"
    return replace(result, sources=kept, detail=detail)
