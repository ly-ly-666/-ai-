"""BM25Okapi 检索模型 — 纯 Python 实现, 支持文档级和句子级索引."""

import math
from collections import defaultdict


class BM25:
    """BM25Okapi 检索模型.

    参数:
        k1: 词频饱和参数, 范围 1.2-2.0, 默认 1.5
        b:  长度归一化参数, 范围 0-1, 默认 0.75
        epsilon: IDF 下限控制, 默认 0.5
    """

    def __init__(self, k1=1.5, b=0.75, epsilon=0.5):
        self.k1 = k1
        self.b = b
        self.epsilon = epsilon

        self.doc_freqs = []          # [{term: freq}] 每篇文档的词频
        self.idf = {}                # {term: idf_value}
        self.doc_len = []            # [doc_length]
        self.avgdl = 0               # 平均文档长度
        self.ndocs = 0               # 文档总数
        self.inverted_index = defaultdict(list)  # term -> [doc_ids]

    def fit(self, corpus_tokens):
        """构建 BM25 索引.

        corpus_tokens: List[List[str]], 每篇文档的分词结果
        """
        self.ndocs = len(corpus_tokens)
        df = defaultdict(int)

        self.doc_freqs = []
        self.doc_len = []
        self.inverted_index = defaultdict(list)

        for doc_id, tokens in enumerate(corpus_tokens):
            self.doc_len.append(len(tokens))
            freq = defaultdict(int)
            for token in tokens:
                freq[token] += 1
            self.doc_freqs.append(freq)
            for term in freq:
                df[term] += 1
                self.inverted_index[term].append(doc_id)

        self.avgdl = sum(self.doc_len) / max(1, self.ndocs)
        self._calc_idf(df)

    def _calc_idf(self, df):
        """计算 IDF, 使用 Robertson-Sparck Jones 公式 + 平滑."""
        self.idf = {}
        negative_idfs = []
        for term, freq in df.items():
            idf = math.log((self.ndocs - freq + 0.5) / (freq + 0.5) + 1)
            self.idf[term] = idf
            if idf < 0:
                negative_idfs.append(idf)

        # 用负 IDF 的平均值作为下限 (BM25Okapi 标准做法)
        if negative_idfs:
            self.epsilon = sum(negative_idfs) / len(negative_idfs)

    def get_scores(self, query_tokens):
        """计算查询对所有文档的 BM25 分数, 返回 [score_per_doc]."""
        scores = [0.0] * self.ndocs
        for term in set(query_tokens):
            if term not in self.idf:
                continue
            idf = self.idf[term]
            if idf < 0:
                idf = self.epsilon
            for doc_id in self.inverted_index.get(term, []):
                freq = self.doc_freqs[doc_id].get(term, 0)
                dl = self.doc_len[doc_id]
                denom = freq + self.k1 * (1 - self.b + self.b * dl / max(self.avgdl, 1))
                scores[doc_id] += idf * (freq * (self.k1 + 1)) / max(denom, 1e-10)
        return scores

    def search(self, query_tokens, top_k=10):
        """返回 top_k 个 (doc_id, score) 结果, 降序排列."""
        scores = self.get_scores(query_tokens)
        ranked = sorted(enumerate(scores), key=lambda x: -x[1])
        return [(doc_id, score) for doc_id, score in ranked[:top_k] if score > 0]
