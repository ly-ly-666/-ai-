"""Chinese keyword search over loaded book pages and sentences.

重构: BM25 + 同义词扩展 + 句子级检索.
"""

import re
from collections import defaultdict

import jieba

from knowledge.bm25 import BM25
from knowledge.synonyms import expand_query
from knowledge.sentence_splitter import split_sentences


STOPWORDS = {
    "的", "了", "是", "在", "和", "与", "或", "及", "并", "而",
    "吗", "呢", "吧", "啊", "哦", "呀", "嘛", "么",
    "我", "你", "他", "她", "它", "我们", "你们", "他们",
    "这", "那", "这些", "那些", "这个", "那个", "这里", "那里",
    "什么", "怎么", "为什么", "如何", "怎样", "一个", "一些",
    "有", "无", "不", "没", "很", "太", "最", "更", "都",
    "也", "就", "还", "又", "再", "才", "但", "但是", "不过",
    "如果", "因为", "所以", "然后", "或者", "并且", "以及",
    "进行", "可以", "应该", "需要", "能够", "必须", "可能",
    "就是", "不是", "没有", "会", "能",
}


def tokenize(text):
    """Tokenize Chinese text with jieba, dropping stopwords and short tokens."""
    words = jieba.lcut(text)
    tokens = []
    for w in words:
        w = w.strip().lower()
        if len(w) < 2:
            continue
        if w in STOPWORDS:
            continue
        if not re.search(r"[\u4e00-\u9fa5a-zA-Z0-9]", w):
            continue
        tokens.append(w)
    return tokens


class KnowledgeSearcher:
    """BM25-based search over pages and sentences."""

    def __init__(self):
        self.books = []

        # 页面级索引 (向后兼容)
        self.page_bm25 = BM25(k1=1.5, b=0.75)
        self.page_tokens = {}          # (book_idx, page_num) -> [tokens]
        self.page_keys = []            # [(book_idx, page_num)] 按索引顺序
        self.total_docs = 0

        # 句子级索引 (新增)
        self.sentence_bm25 = BM25(k1=1.5, b=0.75)
        self.sentences = []            # [{text, tokens, book_idx, book_id, book_title, page, position}]
        self.total_sentences = 0

    def load_books(self, books):
        self.books = books
        self._build_page_index()
        self._build_sentence_index()

    def _build_page_index(self):
        """构建页面级 BM25 索引."""
        all_tokens = []
        self.page_keys = []
        self.page_tokens = {}
        for book_idx, book in enumerate(self.books):
            for page_num, page_text in book.pages.items():
                key = (book_idx, page_num)
                tokens = tokenize(page_text)
                self.page_tokens[key] = tokens
                self.page_keys.append(key)
                all_tokens.append(tokens)
        self.total_docs = len(all_tokens)
        self.page_bm25 = BM25(k1=1.5, b=0.75)
        self.page_bm25.fit(all_tokens)

    def _build_sentence_index(self):
        """构建句子级 BM25 索引 (新增)."""
        all_sentence_tokens = []
        self.sentences = []
        for book_idx, book in enumerate(self.books):
            for page_num, page_text in book.pages.items():
                sentences = split_sentences(page_text)
                for sent_text, position in sentences:
                    sent_tokens = tokenize(sent_text)
                    if len(sent_tokens) < 2:
                        continue
                    self.sentences.append({
                        "text": sent_text,
                        "tokens": sent_tokens,
                        "book_idx": book_idx,
                        "book_id": book.id,
                        "book_title": book.title,
                        "page": page_num,
                        "position": position,
                    })
                    all_sentence_tokens.append(sent_tokens)
        self.total_sentences = len(all_sentence_tokens)
        self.sentence_bm25 = BM25(k1=1.5, b=0.75)
        self.sentence_bm25.fit(all_sentence_tokens)

    def search(self, query, book_id=None, page=1, size=10):
        """页面级搜索 (向后兼容, 内部改用 BM25 + 同义词扩展)."""
        query_tokens = tokenize(query)
        expanded_tokens = expand_query(query_tokens)

        if not expanded_tokens:
            return {
                "query": query,
                "total": 0,
                "page": page,
                "size": size,
                "results": [],
            }

        scores = self.page_bm25.get_scores(expanded_tokens)

        scored = []
        for idx, key in enumerate(self.page_keys):
            book_idx = key[0]
            if book_id and self.books[book_idx].id != book_id:
                continue
            if scores[idx] > 0:
                scored.append((key, scores[idx]))

        scored.sort(key=lambda item: -item[1])
        total = len(scored)
        start = (page - 1) * size
        end = start + size
        page_items = scored[start:end]

        results = []
        for (book_idx, page_num), score in page_items:
            book = self.books[book_idx]
            excerpt = self._make_excerpt(book.pages[page_num], query_tokens)
            results.append({
                "book_id": book.id,
                "book_title": book.title,
                "page": page_num,
                "excerpt": excerpt,
                "score": round(score, 4),
            })

        return {
            "query": query,
            "total": total,
            "page": page,
            "size": size,
            "results": results,
        }

    def search_sentences(self, query, top_k=30):
        """句子级搜索 (新增, 供 Answerer 使用)."""
        query_tokens = tokenize(query)
        expanded_tokens = expand_query(query_tokens)

        if not expanded_tokens:
            return []

        results = self.sentence_bm25.search(expanded_tokens, top_k=top_k)
        return [
            {
                "text": self.sentences[idx]["text"],
                "tokens": self.sentences[idx]["tokens"],
                "book_id": self.sentences[idx]["book_id"],
                "book_title": self.sentences[idx]["book_title"],
                "page": self.sentences[idx]["page"],
                "position": self.sentences[idx]["position"],
                "score": round(score, 4),
            }
            for idx, score in results
        ]

    def get_sentence_data(self):
        """返回全部句子数据 + BM25 索引 (供 Answerer 初始化)."""
        return self.sentence_bm25, self.sentences

    def _make_excerpt(self, text, query_tokens, width=140):
        """Find the first query token in the text and return a window around it."""
        best = -1
        for token in query_tokens:
            idx = text.lower().find(token)
            if idx >= 0 and (best < 0 or idx < best):
                best = idx
        if best < 0:
            best = 0
        start = max(0, best - 60)
        end = min(len(text), best + width)
        excerpt = text[start:end].strip()
        if start > 0:
            excerpt = "…" + excerpt
        if end < len(text):
            excerpt = excerpt + "…"
        return excerpt.replace("\n", " ").replace("\r", " ")
