"""答案合成引擎 — 支持 LLM 生成 + 模板回退.

Pipeline: 查询分析 → BM25句子检索 → 多因子重排 → MMR去冗余 → LLM/模板合成 → 个性化建议
"""

import json
import re

from knowledge.synonyms import expand_query
from knowledge.topics import classify_query
from knowledge.profile import ProfileManager
from knowledge.searcher import tokenize
from knowledge.llm_client import LLMClient


class Answerer:
    """答案合成引擎.

    依赖: BM25句子索引, 主题分类器, 同义词扩展, 跑者档案.
    可选 LLM 增强: 配置 LLM 后用大模型生成回答, 失败自动回退模板.
    """

    def __init__(self, bm25_sentence_index, sentences_data,
                 page_searcher, profile_manager=None, llm_client=None,
                 notes_manager=None, training_manager=None,
                 strength_manager=None, body_metrics_manager=None,
                 shoe_manager=None):
        """
        bm25_sentence_index: BM25 实例, 已 fit 句子索引
        sentences_data: List[dict], 每条: {text, tokens, book_id, book_title, page, position}
        page_searcher: KnowledgeSearcher 实例, 用于页面级搜索补充
        profile_manager: ProfileManager 实例, 可选
        llm_client: LLMClient 实例, 可选, 用于 LLM 增强生成
        notes_manager: NotesManager 实例, 可选, 用于读取训练待办
        training_manager: TrainingManager 实例, 可选, 用于读取训练记录
        strength_manager: StrengthManager 实例, 可选, 用于读取力量训练记录
        body_metrics_manager: BodyMetricsManager 实例, 可选, 用于读取身体指标
        shoe_manager: ShoeManager 实例, 可选, 用于读取跑鞋数据
        """
        self.bm25 = bm25_sentence_index
        self.sentences = sentences_data
        self.page_searcher = page_searcher
        self.profile_manager = profile_manager or ProfileManager()
        self.llm_client = llm_client
        self.notes_manager = notes_manager
        self.training_manager = training_manager
        self.strength_manager = strength_manager
        self.body_metrics_manager = body_metrics_manager
        self.shoe_manager = shoe_manager

    def answer(self, query, top_k_sentences=30, final_count=5, history=None):
        """主入口: LLM 始终主回答, 知识库作为辅助参考.

        Args:
            history: [{"role": "user"/"assistant", "content": "..."}, ...]
                    最近几轮对话, 供 LLM 理解上下文实现追问.
        """
        # 1. 查询分析
        query_tokens = tokenize(query)
        expanded_tokens = expand_query(query_tokens)
        intent, topics = classify_query(query)

        # 2. BM25 句子检索 (作为辅助上下文, 非门卫)
        candidates = self._retrieve_sentences(expanded_tokens, top_k_sentences)

        # 3. 有检索结果时, 重排+去冗余
        selected = []
        if candidates:
            ranked = self._rerank_sentences(candidates, query_tokens, topics)
            selected = self._mmr_select(ranked, final_count, lambda_param=0.7)

        # 4. 追问建议 (基于主题生成)
        follow_ups = self._generate_follow_ups(query, topics, history)

        # 5. LLM 生成回答 (始终优先调用)
        if self.llm_client and self.llm_client.is_available():
            if selected:
                llm_reply = self._generate_with_llm(query, intent, topics, selected, history)
            else:
                llm_reply = self._generate_with_llm_no_context(query, intent, topics, history)

            if llm_reply:
                # 补充来源和搜索结果
                if selected:
                    llm_reply["sources"] = self._deduplicate_sources(selected)
                else:
                    llm_reply["sources"] = []
                search_results = self.page_searcher.search(query, size=5)
                llm_reply["search_results"] = search_results.get("results", []) if isinstance(search_results, dict) else []
                llm_reply["follow_ups"] = follow_ups
                llm_reply["mode"] = "llm"
                return llm_reply

        # 6. LLM 不可用或失败 → 回退模板模式
        if not selected:
            result = self._no_result_answer(query, intent, topics)
            result["follow_ups"] = follow_ups
            return result

        summary = self._generate_summary(query, intent, topics, selected)
        sections = self._compose_sections(selected, intent, topics)

        # 7. 个性化
        personalization = self._add_personalization(query, topics)

        # 8. 来源去重
        sources = self._deduplicate_sources(selected)

        # 9. 补充页面搜索结果
        search_results = self.page_searcher.search(query, size=5)
        search_results_list = search_results.get("results", []) if isinstance(search_results, dict) else []

        return {
            "query": query,
            "intent": intent,
            "topics": [{"id": t["id"], "name": t["name"]} for t in topics[:3]],
            "summary": summary,
            "sections": sections,
            "personalization": personalization,
            "sources": sources,
            "search_results": search_results_list,
            "follow_ups": follow_ups,
            "mode": "template",
        }

    def answer_stream(self, query, top_k_sentences=30, final_count=5, history=None):
        """流式生成回答. yield 事件 dict:

        {"type":"meta", "sources":[...], "topics":[...]}     先发, 前端渲染来源骨架
        {"type":"delta", "content":"..."}                    逐块文本
        {"type":"done", "follow_ups":[...], "personalization":"...",
         "mode":"llm"/"template", "summary":"...", "sources":[...],
         "search_results":[...], "topics":[...]}             结束
        """
        # 1-4: 复用检索+重排+MMR 逻辑
        query_tokens = tokenize(query)
        expanded_tokens = expand_query(query_tokens)
        intent, topics = classify_query(query)
        candidates = self._retrieve_sentences(expanded_tokens, top_k_sentences)
        selected = []
        if candidates:
            ranked = self._rerank_sentences(candidates, query_tokens, topics)
            selected = self._mmr_select(ranked, final_count, lambda_param=0.7)

        follow_ups = self._generate_follow_ups(query, topics, history)
        sources = self._deduplicate_sources(selected) if selected else []
        search_results = self.page_searcher.search(query, size=5)
        search_results_list = search_results.get("results", []) if isinstance(search_results, dict) else []
        topics_list = [{"id": t["id"], "name": t["name"]} for t in topics[:3]]

        # 先发 meta (前端据此渲染来源区骨架)
        yield {
            "type": "meta",
            "sources": sources,
            "topics": topics_list,
            "search_results": search_results_list,
        }

        personalization = self._add_personalization(query, topics)

        # 5: LLM 流式生成
        if self.llm_client and self.llm_client.is_available():
            has_context = bool(selected)
            messages = self._build_llm_messages(
                query, intent, topics, selected, history, has_context=has_context
            )
            full_text = ""
            try:
                for delta in self.llm_client.chat_stream(
                    messages, temperature=0.7, max_tokens=2000
                ):
                    full_text += delta
                    yield {"type": "delta", "content": delta}
            except Exception as e:
                print(f"[LLM] 流式生成失败, 回退模板: {e}")
                if selected:
                    full_text = self._generate_summary(query, intent, topics, selected)
                else:
                    full_text = f"抱歉，在现有知识库中未找到与「{query}」直接相关的内容，请尝试换个问法。"
                yield {"type": "delta", "content": full_text}
                yield {
                    "type": "done",
                    "follow_ups": follow_ups,
                    "personalization": personalization,
                    "mode": "template",
                    "summary": full_text,
                    "sources": sources,
                    "search_results": search_results_list,
                    "topics": topics_list,
                }
                return

            yield {
                "type": "done",
                "follow_ups": follow_ups,
                "personalization": personalization,
                "mode": "llm",
                "summary": full_text,
                "sources": sources,
                "search_results": search_results_list,
                "topics": topics_list,
            }
        else:
            # 无 LLM, 模板模式
            if selected:
                summary = self._generate_summary(query, intent, topics, selected)
            else:
                summary = (
                    f"抱歉，在现有知识库中未找到与「{query}」直接相关的内容。"
                )
            yield {"type": "delta", "content": summary}
            yield {
                "type": "done",
                "follow_ups": follow_ups,
                "personalization": personalization,
                "mode": "template",
                "summary": summary,
                "sources": sources,
                "search_results": search_results_list,
                "topics": topics_list,
            }

    def _retrieve_sentences(self, tokens, top_k):
        """BM25 检索 top_k 候选句子."""
        results = self.bm25.search(tokens, top_k=top_k)
        candidates = []
        for sent_idx, score in results:
            sent_data = self.sentences[sent_idx]
            candidates.append({
                "text": sent_data["text"],
                "tokens": sent_data["tokens"],
                "book_id": sent_data["book_id"],
                "book_title": sent_data["book_title"],
                "page": sent_data["page"],
                "position": sent_data["position"],
                "bm25_score": score,
            })
        return candidates

    def _rerank_sentences(self, candidates, query_tokens, topics):
        """多因子重排: BM25 + 主题加权 + 关键词密度 + 位置 bonus."""
        topic_book_patterns = set()
        for topic in topics:
            for book_pattern in topic.get("preferred_books", []):
                topic_book_patterns.add(book_pattern)

        for cand in candidates:
            score = cand["bm25_score"]

            # 主题偏好加权: 来自 preferred_books 的句子加 20%
            for pattern in topic_book_patterns:
                if pattern in cand["book_title"]:
                    score *= 1.2
                    break

            # 关键词密度: 原始 query 词在句子中的命中率
            sent_text = cand["text"]
            kw_hits = sum(1 for t in query_tokens if t in sent_text)
            kw_density = kw_hits / max(1, len(query_tokens))
            score *= (0.7 + 0.3 * kw_density)

            # 位置 bonus: 每页前 3 句(通常是段落主旨)加 10%
            if cand["position"] < 3:
                score *= 1.1

            cand["final_score"] = score

        candidates.sort(key=lambda x: -x["final_score"])
        return candidates

    def _mmr_select(self, ranked, count, lambda_param=0.7):
        """MMR (Maximal Marginal Relevance) 去冗余选择."""
        if len(ranked) <= count:
            return ranked

        selected = [ranked[0]]
        remaining = ranked[1:]

        while len(selected) < count and remaining:
            best_mmr = -1
            best_idx = 0
            for i, cand in enumerate(remaining):
                relevance = cand["final_score"]
                max_sim = max(
                    self._jaccard_similarity(cand["tokens"], sel["tokens"])
                    for sel in selected
                )
                mmr = lambda_param * relevance - (1 - lambda_param) * max_sim * relevance
                if mmr > best_mmr:
                    best_mmr = mmr
                    best_idx = i

            selected.append(remaining.pop(best_idx))

        return selected

    def _jaccard_similarity(self, tokens_a, tokens_b):
        """Jaccard 相似度, 用于句子冗余检测."""
        set_a = set(tokens_a)
        set_b = set(tokens_b)
        intersection = set_a & set_b
        union = set_a | set_b
        return len(intersection) / max(1, len(union))

    def _build_llm_messages(self, query, intent, topics, selected, history, has_context=True):
        """构建 LLM messages 列表, 供同步 (_generate_with_llm*) 和流式 (answer_stream) 共用.

        has_context=True 时带入检索参考资料; False 时纯对话 (寒暄/通用问题).
        """
        # 构建跑者档案上下文
        profile = self.profile_manager.load()
        profile_ctx = self.profile_manager.get_personalization_context(profile)
        profile_desc = ""
        if profile.weekly_mileage > 0 or profile.goal or profile.injury_history or profile.gender or profile.age or profile.height_cm:
            parts = [f"水平: {profile_ctx['level']}"]
            if profile.gender:
                parts.append(f"性别: {profile.gender}")
            if profile.age:
                parts.append(f"年龄: {profile.age}岁")
            if profile_ctx.get("bmi"):
                parts.append(f"BMI: {profile_ctx['bmi']}")
            if profile_ctx["weekly_mileage"] > 0:
                parts.append(f"周跑量: {profile_ctx['weekly_mileage']}km")
            if profile.resting_hr:
                parts.append(f"静息心率: {profile.resting_hr}bpm")
            if profile.max_hr:
                parts.append(f"最大心率: {profile.max_hr}bpm")
            if profile.goal:
                parts.append(f"目标: {profile.goal}")
            if profile.injury_history:
                parts.append(f"伤病史: {', '.join(profile.injury_history)}")
            profile_desc = "\n跑者档案: " + ", ".join(parts)

        topic_names = "、".join(t["name"] for t in topics[:3]) if topics else "跑步训练"
        todos_ctx = self._get_training_todos_context()
        records_ctx = self._get_training_records_context()
        strength_ctx = self._get_strength_context()
        body_ctx = self._get_body_metrics_context()
        shoe_ctx = self._get_shoe_context()

        if has_context and selected:
            context_parts = []
            for i, sent in enumerate(selected, 1):
                context_parts.append(
                    f"[{i}] 《{sent['book_title']}》第{sent['page']}页: {sent['text']}"
                )
            context = "\n".join(context_parts)

            system_prompt = (
                "你是一位专业的跑步教练，既能日常聊天，又能提供专业的跑步训练指导。\n"
                "下面提供了从专业跑步书籍中检索到的参考资料和跑者的训练待办，请结合这些信息回答。\n"
                "要求：\n"
                "1. 像真人教练一样自然对话，用中文回答，不要机械复述资料\n"
                "2. 消化参考资料后用自己的话讲，结合跑者档案(水平/周跑量/目标/伤病史)给针对性建议，不要泛泛而谈\n"
                "3. 如果跑者有待办训练，结合待办内容给建议\n"
                "4. 如果跑者有最近训练记录，结合实际数据给出反馈和建议\n"
                "5. 如果跑者有力量训练记录，结合力量训练数据给出交叉训练建议\n"
                "6. 用自然 Markdown 组织回答，可用小标题、列表、加粗等\n"
                "7. 如引用资料可提及书名和页码，但不强制逐点标注格式\n"
            )
            user_prompt = (
                f"问题: {query}\n主题: {topic_names}\n"
                f"{profile_desc}{todos_ctx}{records_ctx}{strength_ctx}{body_ctx}{shoe_ctx}\n\n"
                f"检索到的参考资料:\n{context}\n\n"
                "请回答这个跑者的问题。"
            )
        else:
            system_prompt = (
                "你是一位专业的跑步教练, 擅长为跑者提供训练指导。\n"
                "现在跑者问了一个问题, 但这个问题在专业跑步书籍知识库中没有直接匹配的内容。\n"
                "请作为跑步教练直接回答, 可以寒暄、给通用建议、或引导跑者提出更具体的训练问题。\n"
                "回答要自然流畅, 用中文, 不要太长。\n"
            )
            user_prompt = (
                f"跑者问题: {query}\n"
                f"识别主题: {topic_names}\n"
                f"{profile_desc}{todos_ctx}{records_ctx}{strength_ctx}{body_ctx}{shoe_ctx}\n\n"
                "请作为跑步教练回答。如果是寒暄, 自然回应并引导提问。"
                "如果是训练相关问题, 给出你的专业建议。如果跑者有待办训练, 可以结合待办给建议。\n"
            )

        messages = [{"role": "system", "content": system_prompt}]
        # 插入最近对话历史 (最多 6 条), 让 LLM 理解上下文
        if history:
            for msg in history[-6:]:
                role = msg.get("role", "user")
                content = msg.get("content", "")
                if role in ("user", "assistant") and content:
                    messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": user_prompt})
        return messages

    def _generate_with_llm_no_context(self, query, intent, topics, history=None):
        """无检索结果时, 直接用 LLM 回答 (如寒暄、通用问题).

        Args:
            history: 最近几轮对话 [{"role", "content"}], 让 LLM 理解上下文.

        Returns 结构化答案 dict 或 None.
        """
        messages = self._build_llm_messages(
            query, intent, topics, None, history, has_context=False
        )

        try:
            reply = self.llm_client.chat(messages, temperature=0.7, max_tokens=800)
        except Exception as e:
            print(f"[LLM] 无上下文生成失败: {e}")
            return None

        if not reply or not reply.strip():
            return None

        personalization = self._add_personalization(query, topics)

        return {
            "query": query,
            "intent": intent,
            "topics": [{"id": t["id"], "name": t["name"]} for t in topics[:3]],
            "summary": reply.strip(),
            "sections": [],
            "personalization": personalization,
            "sources": [],
            "search_results": [],
        }

    def _get_training_todos_context(self):
        """获取训练待办上下文, 供 LLM 参考."""
        if not self.notes_manager:
            return ""
        try:
            todos = self.notes_manager.list_all()
            if not todos:
                return ""
            lines = []
            for t in todos[:10]:  # 最多 10 条
                status = "✅已完成" if t.get("completed") else "⬜待完成"
                title = t.get("title", "").strip()
                content = t.get("content", "").strip()
                if title and content:
                    lines.append(f"  {status} {title}: {content}")
                elif title:
                    lines.append(f"  {status} {title}")
                elif content:
                    lines.append(f"  {status} {content}")
            if not lines:
                return ""
            return "\n训练待办清单:\n" + "\n".join(lines)
        except Exception:
            return ""

    def _get_training_records_context(self):
        """获取最近训练记录上下文, 供 LLM 参考."""
        if not self.training_manager:
            return ""
        try:
            records = self.training_manager.list_all()
            if not records:
                return ""
            recent = records[:5]
            lines = []
            for r in recent:
                pace_sec = r.get("pace_sec_per_km", 0)
                pace_str = f"{pace_sec // 60}:{pace_sec % 60:02d}" if pace_sec else "未知"
                hr = f" 心率{r['avg_hr']}" if r.get("avg_hr") else ""
                rpe = f" RPE{r['rpe']}" if r.get("rpe") else ""
                rtype = r.get("run_type", "easy")
                dur = f"{r.get('duration_min', 0)}分{r.get('duration_sec', 0)}秒"
                lines.append(
                    f"  {r['date']} {r.get('distance_km', 0)}km {dur} "
                    f"配速{pace_str}/km{hr}{rpe} ({rtype})"
                )
            if not lines:
                return ""
            return "\n最近训练记录:\n" + "\n".join(lines)
        except Exception:
            return ""

    def _get_strength_context(self):
        """获取最近力量训练上下文, 供 LLM 参考."""
        if not self.strength_manager:
            return ""
        try:
            records = self.strength_manager.list_all()
            if not records:
                return ""
            recent = records[:5]
            lines = []
            for r in recent:
                vol = r.get("total_volume", 0)
                lines.append(
                    f"  {r['date']} {r.get('category', '')} "
                    f"{r.get('exercise_name', '')} "
                    f"{r.get('sets', 0)}x{r.get('reps', 0)}"
                    f"@{r.get('weight_kg', 0)}kg (训练量{vol}kg)"
                )
            if not lines:
                return ""
            return "\n最近力量训练:\n" + "\n".join(lines)
        except Exception:
            return ""

    def _get_body_metrics_context(self):
        """获取身体指标上下文 (恢复分数/过度训练预警), 供 LLM 参考."""
        if not self.body_metrics_manager:
            return ""
        try:
            stats = self.body_metrics_manager.get_stats("week")
            if stats.get("count", 0) == 0:
                return ""
            lines = []
            if stats.get("avg_weight"):
                lines.append(f"本周平均体重: {stats['avg_weight']}kg")
            if stats.get("avg_resting_hr"):
                lines.append(f"本周平均静息心率: {stats['avg_resting_hr']}bpm")
            if stats.get("avg_sleep_hours"):
                lines.append(f"本周平均睡眠: {stats['avg_sleep_hours']}h")
            recovery = stats.get("recovery", {})
            if recovery.get("score"):
                lines.append(f"恢复分数: {recovery['score']}/100 ({recovery.get('level', '')})")
            overtrain = stats.get("overtraining", {})
            if overtrain.get("warning"):
                lines.append(f"⚠️ {overtrain['message']}")
            if not lines:
                return ""
            return "\n身体指标:\n" + "\n".join(lines)
        except Exception:
            return ""

    def _get_shoe_context(self):
        """获取跑鞋上下文 (里程/更换提醒), 供 LLM 参考."""
        if not self.shoe_manager:
            return ""
        try:
            shoes = self.shoe_manager.list_all()
            if not shoes:
                return ""
            lines = []
            for s in shoes[:5]:
                if s.get("retired"):
                    continue
                mileage = s.get("current_mileage_km", 0)
                name = f"{s.get('brand', '')} {s.get('model', '')}".strip() or "未命名跑鞋"
                status = "需更换" if mileage >= 800 else f"{mileage}km"
                lines.append(f"  {name}: {status}")
            need_replace = self.shoe_manager.get_need_replace()
            if need_replace:
                names = ", ".join(f"{s.get('brand', '')} {s.get('model', '')}".strip() for s in need_replace)
                lines.append(f"⚠️ 以下跑鞋已达800km建议更换: {names}")
            if not lines:
                return ""
            return "\n跑鞋装备:\n" + "\n".join(lines)
        except Exception:
            return ""

    def _generate_with_llm(self, query, intent, topics, selected, history=None):
        """使用 LLM 生成回答, 基于 RAG 检索结果.

        Args:
            history: 最近几轮对话, 让 LLM 理解上下文实现追问.

        Returns dict {"summary": str, "sections": list} 或 None(失败时).
        """
        messages = self._build_llm_messages(
            query, intent, topics, selected, history, has_context=True
        )

        try:
            reply = self.llm_client.chat(messages, temperature=0.7, max_tokens=2000)
        except Exception as e:
            print(f"[LLM] 生成失败, 回退模板: {e}")
            return None

        return self._parse_llm_reply(reply, selected)

    def _parse_llm_reply(self, reply, selected):
        """解析 LLM 回复为结构化 {summary, sections}.

        放宽策略: 无 --- 分隔时整段作为 summary, sections 为空.
        有 --- 时按「要点N」正则拆分 (向后兼容仍按格式输出的模型).
        """
        if not reply or not reply.strip():
            return None

        reply = reply.strip()
        import re

        # 有 --- 分隔则拆分, 否则整段作 summary
        if "---" in reply:
            parts = reply.split("---", 1)
            summary = parts[0].strip()
            body = parts[1].strip()
        else:
            summary = reply
            body = ""

        sections = []
        if body:
            # 解析要点: 匹配「要点N」或「1.」「1、」等格式
            point_pattern = re.compile(
                r"(?:要点\s*\d+|[1-9]\d*[\.、）])\s*[:：]?\s*", re.MULTILINE
            )
            point_splits = point_pattern.split(body)

            # 去掉第一个空块(分隔符前的内容)
            if point_splits and not point_splits[0].strip():
                point_splits = point_splits[1:]

            # 如果没有匹配到要点格式, 整段作为单个要点
            if not point_splits:
                point_splits = [body] if body.strip() else []

            for i, text in enumerate(point_splits):
                text = text.strip()
                if not text:
                    continue

                # 提取来源标注: (来源: 书名 第N页)
                source_match = re.search(
                    r"[（(]?\s*来源[:：]\s*(.+?)\s*第\s*(\d+)\s*页\s*[）)]?", text
                )
                sent_source = None
                if source_match:
                    book_title = source_match.group(1).strip().rstrip("《》")
                    page = int(source_match.group(2))
                    for s in selected:
                        if s["book_title"] == book_title and s["page"] == page:
                            sent_source = s
                            break
                    text = text[: source_match.start()].strip()

                # 如果没匹配到来源, 使用 selected 中对应位置的来源
                if not sent_source and i < len(selected):
                    sent_source = selected[i]

                sections.append({
                    "point": f"要点{i + 1}",
                    "evidence": text,
                    "source": {
                        "book_title": sent_source["book_title"] if sent_source else "",
                        "page": sent_source["page"] if sent_source else 0,
                        "book_id": sent_source["book_id"] if sent_source else "",
                    },
                    "score": round(sent_source["final_score"], 4) if sent_source else 0,
                })

        if not summary:
            if sections:
                summary = sections[0]["evidence"][:100] + "…"
            else:
                summary = reply[:150]

        return {"summary": summary, "sections": sections}

    def _generate_summary(self, query, intent, topics, selected):
        """根据意图和主题生成概述句."""
        topic_names = "、".join(t["name"] for t in topics[:2]) if topics else "跑步训练"

        templates = {
            "definition": f"关于{topic_names}，根据专业跑步书籍的资料：",
            "how_to": f"关于{topic_names}的方法，综合相关书籍的建议：",
            "why": f"关于{topic_names}的原因，相关资料指出：",
            "should": f"关于{topic_names}的建议：",
            "compare": f"关于{topic_names}的对比分析：",
            "general": f"综合相关跑步书籍，关于{topic_names}的要点如下：",
        }

        intro = templates.get(intent, templates["general"])

        if selected:
            core_sentence = selected[0]["text"]
            if len(core_sentence) > 150:
                core_sentence = core_sentence[:147] + "…"
            return f"{intro}\n{core_sentence}"
        return intro

    def _compose_sections(self, selected, intent, topics):
        """将选中的句子组织为分点论述."""
        sections = []
        for i, sent in enumerate(selected, 1):
            sections.append({
                "point": f"要点{i}",
                "evidence": sent["text"],
                "source": {
                    "book_title": sent["book_title"],
                    "page": sent["page"],
                    "book_id": sent["book_id"],
                },
                "score": round(sent["final_score"], 4),
            })
        return sections

    def _add_personalization(self, query, topics):
        """根据跑者档案添加个性化建议."""
        profile = self.profile_manager.load()

        # 如果档案是默认值(未设置), 不添加个性化
        if profile.weekly_mileage == 0 and not profile.goal and not profile.injury_history:
            return ""

        ctx = self.profile_manager.get_personalization_context(profile)
        parts = []

        # 主题相关的个性化建议
        topic_ids = [t["id"] for t in topics]

        if "training_plan" in topic_ids or "pacing" in topic_ids:
            if ctx["weekly_mileage"] > 0:
                parts.append(f"你目前周跑量{ctx['weekly_mileage']}km")
                if ctx["mileage_warning"]:
                    parts.append(ctx["mileage_warning"])

        if "injury" in topic_ids and ctx["injury_warnings"]:
            parts.extend(ctx["injury_warnings"])

        if "technique" in topic_ids and ctx["level"] == "初级":
            parts.append("作为初级跑者, 建议先关注跑姿基础, 不要急于追求速度")

        if "recovery" in topic_ids and ctx["weekly_mileage"] > 50:
            parts.append("你的周跑量较高, 恢复策略对你尤为重要")

        if ctx["goal"]:
            parts.append(f"针对你的目标「{ctx['goal']}」, 建议结合上述要点制定具体计划")

        if len(parts) == 0:
            return ""

        prefix = f"根据你的{ctx['level']}水平" if ctx["level"] else "个性化建议"
        return prefix + "：" + "；".join(parts) + "。"

    def _deduplicate_sources(self, selected):
        """来源去重."""
        seen = set()
        sources = []
        for sent in selected:
            key = (sent["book_id"], sent["page"])
            if key not in seen:
                seen.add(key)
                sources.append({
                    "book_id": sent["book_id"],
                    "book_title": sent["book_title"],
                    "page": sent["page"],
                })
        return sources

    def _no_result_answer(self, query, intent, topics):
        """无结果时的兜底回答."""
        return {
            "query": query,
            "intent": intent,
            "topics": [{"id": t["id"], "name": t["name"]} for t in topics[:3]],
            "summary": f"抱歉, 在现有知识库中未找到与「{query}」直接相关的内容。",
            "sections": [],
            "personalization": "",
            "sources": [],
            "search_results": [],
            "mode": "template",
            "suggestions": [
                "尝试用更具体的关键词, 如「间歇跑」「VDOT」「跑姿」「热身」",
                "检查是否有错别字",
                "换个角度提问, 如「如何提高配速」而非「怎么跑得快」",
            ],
        }

    # ===== 追问建议生成 =====

    _FOLLOW_UP_MAP = {
        "training_plan": [
            "如何制定一周的训练计划？",
            "不同距离的训练计划有什么区别？",
            "如何安排训练周期和休息日？",
        ],
        "pacing": [
            "什么是VDOT？如何测量？",
            "不同训练强度的配速怎么定？",
            "如何通过间歇训练提高配速？",
        ],
        "technique": [
            "正确的跑步姿势有哪些要点？",
            "前脚掌着地还是脚跟着地？",
            "如何提高步频和步幅？",
        ],
        "injury": [
            "如何预防跑步常见的膝盖伤病？",
            "跑者最容易得哪些伤病？",
            "受伤后如何安全恢复训练？",
        ],
        "strength": [
            "跑者需要做哪些力量训练？",
            "如何安排跑步和力量训练的时间？",
            "核心力量对跑步有什么帮助？",
        ],
        "recovery": [
            "跑后恢复有哪些有效方法？",
            "如何安排休息日？",
            "睡眠对跑步恢复有多重要？",
        ],
        "warmup": [
            "跑前热身应该做哪些动作？",
            "跑后拉伸需要多长时间？",
            "动态热身和静态拉伸有什么区别？",
        ],
        "nutrition": [
            "跑步前后的饮食怎么安排？",
            "长距离跑中如何补给能量？",
            "跑者需要补充哪些营养素？",
        ],
        "race": [
            "比赛前一周如何调整训练？",
            "马拉松比赛怎么分配配速？",
            "赛前饮食和休息有什么注意事项？",
        ],
    }

    _GENERIC_FOLLOW_UPS = [
        "如何根据我的水平制定训练计划？",
        "初学者需要注意什么？",
        "如何避免训练中的常见错误？",
    ]

    def _generate_follow_ups(self, query, topics, history=None):
        """基于主题生成 2-3 个追问建议, 避免重复已问过的问题."""
        asked = set()
        if history:
            for msg in history:
                if msg.get("role") == "user":
                    asked.add(msg.get("content", "").strip())
        asked.add(query.strip())

        candidates = []
        for topic in topics:
            topic_id = topic.get("id", "")
            if topic_id in self._FOLLOW_UP_MAP:
                candidates.extend(self._FOLLOW_UP_MAP[topic_id])

        # 过滤掉已问过的问题
        candidates = [c for c in candidates if c not in asked]

        # 如果不够 3 个, 补充通用建议
        if len(candidates) < 3:
            for g in self._GENERIC_FOLLOW_UPS:
                if g not in asked and g not in candidates:
                    candidates.append(g)

        return candidates[:3]

    # ===== 训练计划解析 =====

    def parse_training_plan(self, plan_text):
        """用 LLM 把自然语言训练计划解析成结构化每日待办列表.

        Args:
            plan_text: 用户输入的训练计划文本, 如 "第一天 30min 轻松跑..."

        Returns:
            list of {day, title, content, priority} 或 None (失败时).
            day: 天数(从1开始), title: 简短标题, content: 详细内容, priority: high/normal/low
        """
        if not self.llm_client:
            return None

        system_prompt = (
            "你是一位跑步教练助手。用户会给你一段训练计划描述，请将它解析成结构化的每日训练待办列表。\n"
            "规则：\n"
            "1. 识别每一天的训练内容（用户可能用\"第一天\"\"第1天\"\"Day 1\"或直接写日期等方式描述）\n"
            "2. 如果某天是休息日（如\"休\"\"休息\"\"rest\"），也创建一条，标题含\"休息\"\n"
            "3. 每条待办包含：\n"
            "   - day: 天数（整数，从1开始连续编号）\n"
            "   - title: 简短标题，格式\"第N天 + 运动类型 + 关键参数\"（如\"第1天 30min 轻松跑\"）\n"
            "   - content: 详细训练内容，保留用户描述的所有细节（时长、配速要求、心率区间、动作组数等）\n"
            "   - priority: 优先级——\"high\"=力量训练/冲刺/间歇等强度课，\"normal\"=轻松跑/E跑/中等强度，\"low\"=休息日\n"
            "4. 如果用户写的不是按天编排的计划（如只描述了一个训练内容），就创建一条即可\n\n"
            "只返回纯JSON数组，不要任何解释文字、不要markdown代码块标记。格式示例：\n"
            '[{"day":1,"title":"第1天 30min 轻松跑","content":"不要看配速，体感舒适，能够正常讲话，可以跑走结合","priority":"normal"},'
            '{"day":2,"title":"第3天 休息","content":"休息恢复","priority":"low"}]'
        )

        user_prompt = f"用户训练计划：\n{plan_text}"

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        try:
            reply = self.llm_client.chat(messages, temperature=0.3, max_tokens=2000)
        except Exception as e:
            print(f"[LLM] 训练计划解析失败: {e}")
            return None

        if not reply or not reply.strip():
            return None

        # 提取 JSON 数组 (兼容模型可能包裹 ```json ... ``` 的情况)
        import re
        json_match = re.search(r'\[.*\]', reply.strip(), re.DOTALL)
        if not json_match:
            print(f"[LLM] 训练计划解析: 未找到JSON数组, reply={reply[:200]}")
            return None

        try:
            items = json.loads(json_match.group())
        except json.JSONDecodeError as e:
            print(f"[LLM] 训练计划解析: JSON解析失败: {e}")
            return None

        if not isinstance(items, list) or not items:
            return None

        results = []
        for item in items:
            if not isinstance(item, dict):
                continue
            day = item.get("day", len(results) + 1)
            try:
                day = int(day)
            except (ValueError, TypeError):
                day = len(results) + 1

            title = str(item.get("title", f"第{day}天")).strip()
            content = str(item.get("content", "")).strip()
            priority = str(item.get("priority", "normal")).strip()
            if priority not in ("high", "normal", "low"):
                priority = "normal"

            results.append({
                "day": day,
                "title": title,
                "content": content,
                "priority": priority,
            })

        return results if results else None
