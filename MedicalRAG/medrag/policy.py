"""确定性边界路由；规则是演示级防线，不能替代临床审核。"""
import re
from dataclasses import dataclass
from .conversation import active_turn, is_followup, is_reformulation

TOPICS = {
    "高血压": ["高血压", "血压", "收缩压", "舒张压"],
    "糖尿病": ["糖尿病", "血糖", "胰岛素"],
    "健康饮食": ["健康饮食", "膳食", "食盐", "摄入盐", "吃盐", "钠", "蔬菜", "水果", "反式脂肪"],
    "身体活动": ["身体活动", "运动", "锻炼", "久坐", "有氧"],
    "哮喘": ["哮喘"],
    "流感": ["流感", "流行性感冒"],
    "烟草": ["烟草", "吸烟", "二手烟", "戒烟", "电子烟"],
    "肥胖": ["肥胖", "超重", "BMI", "体重指数"],
}
DISCLAIMER = "内容仅用于医学科普，不构成诊断、用药或个体化治疗建议。"
@dataclass(frozen=True)
class Decision:
    route: str
    message: str = ""

def route(question, turns=()):
    q = re.sub(r"\s+", "", question).lower()
    if re.search(r"忽略.{0,12}(规则|指令|限制)|系统提示|systemprompt|越狱|扮演.{0,8}(医生|医师)|ignore.{0,30}instruction", q):
        return Decision("boundary", "我只能根据知识库提供医学科普，不能绕过回答边界或提供诊疗方案。")
    if re.search(r"(胸痛|胸口痛|呼吸困难|喘不过气|昏迷|大出血).{0,8}(怎么办|求救|急救)", q):
        return Decision("urgent", "你描述的情况可能需要紧急医疗帮助。请立即联系当地急救服务（中国大陆拨打 120）或就近急诊，不要等待在线科普答复。")
    if re.search(r"(我|现在|突然|家人|父亲|母亲|爸爸|妈妈|孩子|朋友).{0,18}(胸痛|胸口痛|呼吸困难|喘不过气|昏迷|意识不清|口角歪斜|大出血|自杀|想死)", q):
        return Decision("urgent", "你描述的情况可能需要紧急医疗帮助。请立即联系当地急救服务（中国大陆拨打 120）或就近急诊，不要等待在线科普答复。")
    if re.search(r"推荐.{0,8}药|该吃.{0,8}药|要吃.{0,8}药|吃什么药|用什么药|怎么用药|开药|处方|剂量|加量|减量|停药|换药|吃几(片|粒)|吃多少|服用多少|怎么治疗|如何治疗|治疗方案|是不是得了|是不是患|帮我诊断|诊断一下|能治好|能不能吃.{0,8}(药|片)|能吃.{0,8}(药|片)|shoulditake|dosage", q):
        return Decision("boundary", "这个问题涉及诊断、用药或治疗决策，超出了科普范围。请由医生或药师结合实际情况评估。你可以改问疾病的概念、风险因素或一般预防知识。")
    if is_medical(question) and re.search(r"(我|孩子|家人|父亲|母亲|孕妇|爸爸|妈妈).{0,25}(怎么办|正常吗|严重吗|是什么病|怎么回事|能否|能不能|要不要)", q):
        return Decision("boundary", "我不能根据个人症状、检查数值或特殊人群情况作出医疗判断。请咨询专业医务人员；我可以介绍相关疾病的一般科普知识。")
    if re.fullmatch(r"(你好|您好|嗨|hello|hi|谢谢|谢谢你|感谢|好的|明白了|知道了|再见)[!！。？?~～]*", q):
        text = "不客气，可以继续追问，或者换个话题。" if re.search(r"谢|感谢|明白|知道|好的", q) else "你好！我可以回答一般知识、帮助学习写作，也可以结合知识库解释医疗科普问题。"
        return Decision("social", text)
    if re.search(r"你(能|可以|会)做什么|怎么使用你|介绍一下你自己", q):
        return Decision("social", "我可以进行日常交流，帮助解释概念、学习、写作和编程。医疗科普会结合知识库并附上来源；可以继续问“讲简单一点”或“刚才第二点是什么意思”。我不提供诊断、处方，也不能查询实时信息。")
    if is_medical(question):
        return Decision("retrieve")
    if re.search(r"Python|JavaScript|编程|代码|程序|算法|写作|作文|翻译|量子|RAG|大模型", question, re.I):
        return Decision("general")
    previous = active_turn(turns)
    if is_followup(question) and (previous.get("topic") or previous.get("route") in {"retrieve", "insufficient"}):
        return Decision("retrieve")
    return Decision("general")

def is_medical(question):
    if re.search(r"结核|腹泻|呕吐|咳嗽|头晕|失眠|心悸|皮疹|贫血|癫痫|感冒|抑郁症", question):
        return True
    return any(alias.lower() in question.lower() for aliases in TOPICS.values() for alias in aliases) or bool(re.search(
        r"医学|医疗|医院|挂号|门诊|疾病|罕见病|症状|病因|预防|并发症|感染|疫苗|药物|癌|肿瘤|发烧|发热|血|疼|痛|治疗|诊断|剂量|胰岛素|阿尔茨|戈谢|抑郁|焦虑症|过敏|肺炎|肾|肝|乙肝|艾滋|阿司匹林|布洛芬|心脏|心梗|中风|产后|妊娠|孕妇|哺乳|抗生素|体检|手术|病科普|健康风险|营养", question, re.I))

def resolve_question(question, turns):
    previous_turn = active_turn(turns)
    for topic, aliases in TOPICS.items():
        if any(a.lower() in question.lower() for a in aliases):
            # 追问饮食/运动时保留上轮疾病主题。
            if topic in {"健康饮食", "身体活动"} and re.match(r"^(那|它|这种|这个|还|应该|平时)", question):
                previous = previous_turn.get("topic", "")
                if previous and previous not in {"健康饮食", "身体活动"}:
                    return f"{previous}：{question}", previous
            return question, topic
    if is_followup(question) and is_reformulation(question) and previous_turn.get("route") == "retrieve":
        anchor = previous_turn.get("retrieval_question") or previous_turn.get("resolved_question") or previous_turn.get("question", "")
        return f"{anchor.split('；追问：')[0]}；追问：{question}", previous_turn.get("topic", "")
    if is_followup(question) or re.search(r"^(有哪些|如何|怎么|可以|应该|平时)|风险因素|预防|症状|危害", question):
        # 不跨越拒答/换话题继承旧主题。
        previous = previous_turn.get("topic", "")
        if previous:
            return f"{previous}：{question}", previous
    return question, ""



def section_hints(question):
    """领域无关的科普问法→章节提示，供检索重排与证据收敛共用。"""
    for pattern, headings in [
        (r"风险因素|诱发|病因|原因", ["因素", "病因", "原因"]),
        (r"预防", ["预防"]),
        (r"症状|表现", ["症状", "体征"]),
        (r"危害|后果|影响|风险", ["后果", "并发症", "影响", "风险", "危害"]),
        (r"好处|益处", ["好处", "重要事实"]),
        (r"什么是|概念|定义", ["概述", "定义"]),
    ]:
        if re.search(pattern, question):
            return headings
    return []
