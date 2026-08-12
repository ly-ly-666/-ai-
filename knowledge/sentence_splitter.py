"""中文句子分割器 — 将页面文本切分为有意义的句子单元."""

import re

# 句子结束符: 中文句号/感叹号/问号/分号/省略号 + 换行
SENTENCE_END_PATTERN = re.compile(r'([。！？；…\n]+)')

# 过滤规则
MIN_SENTENCE_LENGTH = 8
MAX_SENTENCE_LENGTH = 500

# 噪声模式: 页码/版权标记/纯数字/纯标点
NOISE_PATTERNS = [
    re.compile(r'^\d+$'),
    re.compile(r'^[=\-\*\s]+$'),
    re.compile(r'^(版权|本书|书名|著者|字数|电子书|Copyright)'),
    re.compile(r'^PAGE\s+\d+', re.I),
    re.compile(r'^第\d+页$'),
    re.compile(r'^[\d\s\.\-]+$'),
]


def _is_valid_sentence(sent):
    """过滤无效句子: 过短/纯噪声."""
    if len(sent) < MIN_SENTENCE_LENGTH or len(sent) > MAX_SENTENCE_LENGTH:
        return False
    for pattern in NOISE_PATTERNS:
        if pattern.match(sent):
            return False
    return True


def split_sentences(text):
    """将文本分割为句子列表.

    返回: [(sentence, position), ...]
        sentence  — 句子文本(含结束标点)
        position  — 句子在页面中的序号(第几个句子, 从0开始)
    """
    parts = SENTENCE_END_PATTERN.split(text)
    sentences = []
    current = ""
    pos = 0
    for part in parts:
        if SENTENCE_END_PATTERN.match(part):
            current += part
            sent = current.strip()
            if _is_valid_sentence(sent):
                sentences.append((sent, pos))
                pos += 1
            current = ""
        else:
            current += part
    # 处理末尾无结束符的情况
    if current.strip() and _is_valid_sentence(current.strip()):
        sentences.append((current.strip(), pos))
    return sentences
