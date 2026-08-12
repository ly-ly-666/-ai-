"""Quick smoke test for the knowledge loader, searcher, and answerer."""

import os
import sys

from knowledge.loader import load_books
from knowledge.searcher import KnowledgeSearcher
from knowledge.answerer import Answerer
from knowledge.profile import ProfileManager
from knowledge.bm25 import BM25
from knowledge.sentence_splitter import split_sentences
from knowledge.synonyms import expand_query, get_synonyms
from knowledge.topics import classify_query


def test_sentence_splitter():
    """测试句子分割."""
    print("\n=== 句子分割测试 ===")
    text = "跑步是一项很好的运动。你需要注意跑姿！步频是多少？\n版权所有。123"
    sentences = split_sentences(text)
    print(f"  输入文本: {text}")
    print(f"  分割结果: {len(sentences)} 句")
    for sent, pos in sentences:
        print(f"    [{pos}] {sent}")
    assert len(sentences) >= 2, "应至少分割出 2 句"
    # 版权和纯数字应被过滤
    for sent, _ in sentences:
        assert "版权" not in sent, "版权信息应被过滤"
    print("  PASSED")


def test_bm25():
    """测试 BM25 打分."""
    print("\n=== BM25 测试 ===")
    corpus = [
        ["跑步", "训练", "配速", "提高"],
        ["间歇跑", "训练", "强度"],
        ["拉伸", "热身", "恢复"],
    ]
    bm25 = BM25(k1=1.5, b=0.75)
    bm25.fit(corpus)
    scores = bm25.get_scores(["训练", "配速"])
    print(f"  文档0分数: {scores[0]:.4f} (应最高)")
    print(f"  文档1分数: {scores[1]:.4f}")
    print(f"  文档2分数: {scores[2]:.4f}")
    assert scores[0] > scores[2], "包含'配速'的文档应得分更高"
    results = bm25.search(["训练", "配速"], top_k=2)
    print(f"  Top-2: {results}")
    assert len(results) == 2
    print("  PASSED")


def test_synonyms():
    """测试同义词扩展."""
    print("\n=== 同义词扩展测试 ===")
    tokens = ["配速"]
    expanded = expand_query(tokens)
    print(f"  原始: {tokens}")
    print(f"  扩展: {expanded}")
    assert "pace" in expanded, "应扩展出 pace"
    assert "速度控制" in expanded, "应扩展出 速度控制"

    syns = get_synonyms("VDOT")
    print(f"  VDOT 同义词: {syns}")
    assert "最大摄氧量" in syns, "应包含 最大摄氧量"
    print("  PASSED")


def test_topics():
    """测试主题分类."""
    print("\n=== 主题分类测试 ===")
    intent, topics = classify_query("如何预防膝盖伤病")
    print(f"  查询: 如何预防膝盖伤病")
    print(f"  意图: {intent}")
    print(f"  主题: {[t['name'] for t in topics]}")
    assert intent == "how_to", "应识别为 how_to 意图"
    topic_ids = [t["id"] for t in topics]
    assert "injury" in topic_ids, "应分类到伤病预防"
    print("  PASSED")


def test_profile():
    """测试跑者档案."""
    print("\n=== 跑者档案测试 ===")
    import tempfile
    import os
    tmpdir = tempfile.mkdtemp()
    pm = ProfileManager(os.path.join(tmpdir, "test_profile.json"))
    profile = pm.load()
    print(f"  初始档案: level={profile.level}, mileage={profile.weekly_mileage}")

    pm.update({
        "weekly_mileage": 45,
        "running_years": 2,
        "goal": "全马破4",
        "injury_history": ["膝盖"],
    })
    profile = pm.load()
    print(f"  更新后: level={profile.level}, mileage={profile.weekly_mileage}, goal={profile.goal}")
    assert profile.weekly_mileage == 45
    assert profile.goal == "全马破4"
    assert "膝盖" in profile.injury_history

    ctx = pm.get_personalization_context(profile)
    print(f"  个性化上下文: level={ctx['level']}, warnings={ctx['injury_warnings']}")
    assert len(ctx["injury_warnings"]) > 0, "应有膝关节伤病警告"
    print("  PASSED")


def test_full_system():
    """端到端测试: 加载书籍 → 搜索 → 答案合成."""
    print("\n=== 全系统端到端测试 ===")
    data_dir = os.getcwd()
    books = load_books(data_dir)
    print(f"  书籍数量: {len(books)}")
    for b in books:
        print(f"    - {b.title} | {b.page_count} 页")

    searcher = KnowledgeSearcher()
    searcher.load_books(books)
    print(f"  页面索引: {searcher.total_docs} 页")
    print(f"  句子索引: {searcher.total_sentences} 句")

    # 测试句子搜索
    for q in ["间歇跑", "配速", "VDOT"]:
        results = searcher.search_sentences(q, top_k=3)
        print(f"\n  句子搜索 [{q}]: {len(results)} 条")
        for r in results[:2]:
            excerpt = r["text"][:60].replace("\n", " ")
            print(f"    [{r['book_title']} p{r['page']}] {excerpt}...")

    # 测试答案合成
    import tempfile
    tmpdir = tempfile.mkdtemp()
    pm = ProfileManager(os.path.join(tmpdir, "test_profile.json"))
    bm25_idx, sentences_data = searcher.get_sentence_data()
    answerer = Answerer(bm25_idx, sentences_data, searcher, pm)

    for q in ["如何提高配速", "跑前热身怎么做", "如何预防跑步伤病"]:
        result = answerer.answer(q)
        print(f"\n  答案合成 [{q}]:")
        print(f"    意图: {result['intent']}")
        print(f"    主题: {[t['name'] for t in result['topics']]}")
        print(f"    摘要: {result['summary'][:80]}...")
        print(f"    要点数: {len(result['sections'])}")
        print(f"    来源数: {len(result['sources'])}")
        if result["sections"]:
            print(f"    要点1来源: {result['sections'][0]['source']['book_title']} p{result['sections'][0]['source']['page']}")
        assert result["summary"], "应有摘要"
        assert len(result["sections"]) > 0, "应有至少 1 个要点"

    print("\n  PASSED")


def main():
    test_sentence_splitter()
    test_bm25()
    test_synonyms()
    test_topics()
    test_profile()
    test_full_system()
    print("\n" + "=" * 46)
    print("  所有测试通过!")
    print("=" * 46)


if __name__ == "__main__":
    main()
