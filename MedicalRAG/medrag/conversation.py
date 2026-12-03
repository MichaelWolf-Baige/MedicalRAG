"""会话上下文与追问识别，不依赖模型或存储实现。"""
import re

FOLLOWUP = r"^(那|那么|它|这种|这个|这些|还有|也|再|继续|展开|详细|简单|通俗|总结|换个|举|刚才|上面|前面|第[一二三四五六七八九十0-9]+)|什么意思|为什么|怎么理解|说简单|说通俗|用一句话|列成|整理成"
REFORMULATE = r"简单|通俗|总结|换个|举例|例子|刚才|上面|前面|第[一二三四五六七八九十0-9]+|详细|展开|列成|整理成|用一句话|继续"

def active_turn(turns):
    return next((turn for turn in reversed(turns[-6:]) if turn.get("route") != "social"), {})

def is_followup(question):
    return bool(re.search(FOLLOWUP, question))

def is_reformulation(question):
    return bool(re.search(REFORMULATE, question))

def history_messages(turns, general=False):
    """保留最近六轮真实问答，按字符预算裁剪；历史不是知识来源。"""
    selected = []
    budget = 2200
    for turn in reversed(turns[-6:]):
        if general and turn.get("route") not in {"general", "social"}:
            break
        if turn.get("route") in {"boundary", "urgent"}:
            break
        question = str(turn.get("question", ""))[:300]
        answer = str(turn.get("answer", ""))[:650]
        if not question or not answer:
            continue
        cost = len(question) + len(answer)
        if cost > budget:
            break
        selected.append([{"role": "user", "content": question},
                         {"role": "assistant", "content": answer}])
        budget -= cost
    return [message for pair in reversed(selected) for message in pair]
