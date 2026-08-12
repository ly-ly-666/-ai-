"""跑步术语同义词词典 + 查询扩展引擎."""

# 同义词组: 每组内的词视为等价, 查询中任一词可扩展为整组
SYNONYM_GROUPS = [
    # 配速与强度
    ["配速", "pace", "速度控制", "每公里时间"],
    ["间歇跑", "间歇训练", "interval", "反复跑", "间歇"],
    ["节奏跑", "乳酸阈值跑", "tempo", "门槛跑"],
    ["长距离慢跑", "LSD", "长跑", "耐力跑", "长距离"],
    ["冲刺", "速度训练", "sprint", "加速跑"],
    ["心率", "HR", "脉搏", "心跳"],
    ["VDOT", "最大摄氧量", "VO2max", "摄氧量"],
    ["训练强度", "强度区间", "训练负荷"],

    # 跑姿与技术
    ["跑姿", "跑步姿势", "跑步技术", "跑法", "跑姿技术"],
    ["步频", "cadence", "步频节奏"],
    ["步幅", "步长", "stride", "跨步"],
    ["落地", "触地", "着地", "脚着地方式"],
    ["前脚掌", "前足", "脚掌落地"],
    ["后跟", "后足", "脚跟着地"],
    ["摆臂", "手臂摆动", "上肢动作"],
    ["核心", "核心力量", "核心肌群", "core"],

    # 训练方法
    ["热身", "准备活动", "warmup", "warm-up", "热身运动"],
    ["拉伸", "牵拉", "伸展", "柔韧性", "拉伸运动"],
    ["整理活动", "放松", "冷身", "cooldown", "cool-down"],
    ["力量训练", "力量练习", "肌力训练", "抗阻训练", "strength"],
    ["周期训练", "周期化", "periodization", "周期化训练", "训练周期"],
    ["大周期", "宏观周期", "训练大周期"],
    ["中周期", "训练中周期", "mesocycle"],
    ["微周期", "训练微周期", "小周期", "microcycle"],
    ["减量", "减量训练", "taper", "赛前减量"],

    # 伤病与恢复
    ["伤病", "损伤", "受伤", "运动损伤", "伤病预防"],
    ["膝盖", "膝关节", "膝盖疼痛", "膝伤"],
    ["足底筋膜炎", "足底", "足弓"],
    ["跟腱", "跟腱炎", "阿基里斯腱"],
    ["髂胫束", "ITB", "髂胫束综合征"],
    ["恢复", "休息", "恢复训练", "recovery"],
    ["按摩", "筋膜放松", "泡沫轴", "自我按摩"],
    ["睡眠", "休息质量", "睡眠恢复"],

    # 比赛距离
    ["马拉松", "全马", "42K", "42.195"],
    ["半马", "半程马拉松", "21K", "21.0975"],
    ["10K", "十公里", "10公里"],
    ["5K", "五公里", "5公里"],

    # 营养
    ["营养", "饮食", "补给策略", "营养补充"],
    ["补水", "水分补充", "饮水", "hydration"],
    ["能量胶", "能量补充", "gel", "能量补给"],
    ["电解质", "盐分", "矿物质"],

    # 装备
    ["跑鞋", "鞋子", "运动鞋", "footwear"],
    ["心率表", "运动手表", "GPS手表", "穿戴设备"],
]

# 构建反向索引: 词 -> 同义词组ID
_TERM_TO_GROUP = {}
for _group_id, _group in enumerate(SYNONYM_GROUPS):
    for _term in _group:
        _TERM_TO_GROUP[_term.lower()] = _group_id


def expand_query(tokens):
    """查询扩展: 对每个 token, 加入其同义词组中的其他词.

    返回: 扩展后的 token 列表(去重)
    """
    expanded = set(tokens)
    for token in tokens:
        group_id = _TERM_TO_GROUP.get(token.lower())
        if group_id is not None:
            for synonym in SYNONYM_GROUPS[group_id]:
                expanded.add(synonym)
    return list(expanded)


def get_synonyms(term):
    """查询单个词的同义词列表."""
    group_id = _TERM_TO_GROUP.get(term.lower())
    if group_id is None:
        return []
    return [s for s in SYNONYM_GROUPS[group_id] if s.lower() != term.lower()]
