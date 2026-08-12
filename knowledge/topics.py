"""跑步知识主题分类 — 基于关键词规则的意图+主题识别."""

from collections import defaultdict

# 主题定义: id, 名称, 关键词, 偏好书籍
TOPICS = [
    {
        "id": "training_plan",
        "name": "训练计划",
        "keywords": ["计划", "课表", "周训练", "训练安排", "备战", "训练周期",
                      "周期", "阶段", "大周期", "中周期", "微周期", "减量", "taper",
                      "赛季", "年度计划", "训练负荷"],
        "preferred_books": ["丹尼尔斯", "汉森", "周期训练"],
    },
    {
        "id": "technique",
        "name": "跑姿技术",
        "keywords": ["跑姿", "姿势", "步频", "步幅", "落地", "触地", "着地",
                      "摆臂", "前脚掌", "后跟", "跑法", "跑步技术", "cadence",
                      "stride", "核心", "重心", "前倾"],
        "preferred_books": ["姿势跑法", "无伤跑法"],
    },
    {
        "id": "injury",
        "name": "伤病预防",
        "keywords": ["伤病", "损伤", "受伤", "疼痛", "膝盖", "膝关节", "足底",
                      "筋膜炎", "跟腱", "髂胫束", "ITB", "应力性骨折", "扭伤",
                      "预防", "无伤", "伤病预防", "过劳"],
        "preferred_books": ["无伤跑法", "拉伸"],
    },
    {
        "id": "strength",
        "name": "力量训练",
        "keywords": ["力量", "肌力", "核心", "深蹲", "硬拉", "卧推", "负重",
                      "抗阻", "力量训练", "力量练习", "肌力训练", "体能", "NSCA",
                      "爆发力", "弹跳"],
        "preferred_books": ["美国国家体能协会", "无伤跑法"],
    },
    {
        "id": "recovery",
        "name": "恢复休息",
        "keywords": ["恢复", "休息", "放松", "睡眠", "按摩", "筋膜", "泡沫轴",
                      "冷身", "整理活动", "恢复训练", "recovery", "疲劳", "过度训练"],
        "preferred_books": ["丹尼尔斯", "拉伸", "无伤跑法"],
    },
    {
        "id": "pacing",
        "name": "配速强度",
        "keywords": ["配速", "pace", "强度", "VDOT", "VO2max", "最大摄氧量",
                      "心率", "区间", "阈值", "乳酸", "训练强度", "T配速",
                      "I配速", "E配速", "M配速", "R配速"],
        "preferred_books": ["丹尼尔斯", "汉森"],
    },
    {
        "id": "warmup_stretch",
        "name": "热身拉伸",
        "keywords": ["热身", "准备活动", "warmup", "拉伸", "牵拉", "伸展",
                      "柔韧", "动态拉伸", "静态拉伸", "活动度", "关节"],
        "preferred_books": ["拉伸", "无伤跑法"],
    },
    {
        "id": "nutrition",
        "name": "营养补给",
        "keywords": ["营养", "饮食", "补给", "水分", "能量胶", "电解质",
                      "碳水", "蛋白质", "脂肪", "维生素", "矿物质", "补水",
                      "赛前饮食", "赛后补给"],
        "preferred_books": ["丹尼尔斯", "汉森"],
    },
    {
        "id": "race_strategy",
        "name": "比赛策略",
        "keywords": ["比赛", "赛事", "马拉松", "半马", "全马", "配速策略",
                      "赛前", "赛中", "赛后", "起跑", "终点", "补给站",
                      "比赛日", "战术"],
        "preferred_books": ["汉森", "丹尼尔斯"],
    },
]

# 意图类型: 关键词模式
INTENT_PATTERNS = {
    "definition": ["什么是", "什么叫", "是指", "是啥", "含义", "定义", "概念"],
    "how_to": ["如何", "怎么", "怎样", "怎么做", "如何做", "方法", "步骤", "怎样做"],
    "why": ["为什么", "为何", "原因", "为什么会", "为何会"],
    "should": ["应该", "是否", "要不要", "能不能", "可以吗", "是否应该", "建议"],
    "compare": ["区别", "对比", "和.*比", "哪个好", "差异", "不同"],
}


def classify_query(query):
    """分类查询, 返回 (intent, topics).

    intent: str, 意图类型 (definition/how_to/why/should/compare/general)
    topics: List[dict], 按置信度降序, 每项含 id/name/confidence/matched_keywords/preferred_books
    """
    query_lower = query.lower()

    # 1. 意图识别
    intent = "general"
    for intent_type, patterns in INTENT_PATTERNS.items():
        for p in patterns:
            if p in query_lower:
                intent = intent_type
                break
        if intent != "general":
            break

    # 2. 主题识别: 统计每个主题的关键词命中数
    topic_scores = defaultdict(lambda: {"count": 0, "matched": []})
    for topic in TOPICS:
        for kw in topic["keywords"]:
            if kw.lower() in query_lower:
                topic_scores[topic["id"]]["count"] += 1
                topic_scores[topic["id"]]["matched"].append(kw)

    # 3. 排序, 置信度 = 命中数
    topics = []
    for topic in TOPICS:
        score_data = topic_scores.get(topic["id"])
        if score_data and score_data["count"] > 0:
            topics.append({
                "id": topic["id"],
                "name": topic["name"],
                "confidence": score_data["count"],
                "matched_keywords": score_data["matched"],
                "preferred_books": topic["preferred_books"],
            })

    topics.sort(key=lambda x: -x["confidence"])
    return intent, topics


def get_topic_by_id(topic_id):
    """根据 ID 获取主题配置."""
    for topic in TOPICS:
        if topic["id"] == topic_id:
            return topic
    return None
