/* ===== 跑步AI教练 - 前端逻辑 ===== */

/* ---------- State ---------- */
let currentTab = "qa";
let isLoading = false;
let editingNoteId = null;
let notes = [];
let currentFilter = "all";
let selectMode = false;
let selectedIds = new Set();
let currentView = "list";
let calendarMonth = new Date().getMonth();
let calendarYear = new Date().getFullYear();
let selectedPriority = "normal";

const STORAGE_KEY = "running_coach_notes";

/* ---------- DOM helpers ---------- */
const $ = (id) => document.getElementById(id);

function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
}

function formatDate(dateStr) {
    const d = new Date(dateStr);
    if (Number.isNaN(d.getTime())) return dateStr;
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
}

function formatTime(dateStr) {
    const d = new Date(dateStr);
    if (Number.isNaN(d.getTime())) return "";
    const h = String(d.getHours()).padStart(2, "0");
    const m = String(d.getMinutes()).padStart(2, "0");
    return `${h}:${m}`;
}

function todayString() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/* ---------- Markdown renderer ---------- */
function inlineMd(text) {
    text = escapeHtml(text);
    text = text.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    text = text.replace(/__(.+?)__/g, "<strong>$1</strong>");
    text = text.replace(/\*([^*]+?)\*/g, "<em>$1</em>");
    text = text.replace(/`([^`]+)`/g, "<code>$1</code>");
    return text;
}

function renderMarkdown(text) {
    if (!text) return "";
    const lines = text.split("\n");
    const html = [];
    let inList = false;
    let listTag = "";

    for (let line of lines) {
        const t = line.trim();

        if (t.startsWith("### ")) {
            if (inList) { html.push(`</${listTag}>`); inList = false; }
            html.push(`<h4>${inlineMd(t.slice(4))}</h4>`);
        } else if (t.startsWith("## ")) {
            if (inList) { html.push(`</${listTag}>`); inList = false; }
            html.push(`<h3>${inlineMd(t.slice(3))}</h3>`);
        } else if (t.startsWith("# ")) {
            if (inList) { html.push(`</${listTag}>`); inList = false; }
            html.push(`<h3>${inlineMd(t.slice(2))}</h3>`);
        } else if (/^[-*•]\s+/.test(t)) {
            if (!inList || listTag !== "ul") {
                if (inList) html.push(`</${listTag}>`);
                html.push("<ul>");
                inList = true;
                listTag = "ul";
            }
            html.push(`<li>${inlineMd(t.replace(/^[-*•]\s+/, ""))}</li>`);
        } else if (/^\d+[.、)]\s+/.test(t)) {
            if (!inList || listTag !== "ol") {
                if (inList) html.push(`</${listTag}>`);
                html.push("<ol>");
                inList = true;
                listTag = "ol";
            }
            html.push(`<li>${inlineMd(t.replace(/^\d+[.、)]\s+/, ""))}</li>`);
        } else if (t === "" || t === "---") {
            if (inList) { html.push(`</${listTag}>`); inList = false; }
            if (t === "---") continue;
        } else {
            if (inList) { html.push(`</${listTag}>`); inList = false; }
            html.push(`<p>${inlineMd(t)}</p>`);
        }
    }
    if (inList) html.push(`</${listTag}>`);
    return html.join("\n");
}

/* ---------- Chat history persistence ---------- */
const CHAT_KEY = "running_coach_chat";
let chatHistory = [];

function saveChatHistory() {
    try {
        localStorage.setItem(CHAT_KEY, JSON.stringify(chatHistory.slice(-30)));
    } catch { /* quota exceeded - silent */ }
}

function loadChatHistory() {
    try {
        const saved = localStorage.getItem(CHAT_KEY);
        if (saved) {
            chatHistory = JSON.parse(saved) || [];
        }
    } catch { chatHistory = []; }
}

function clearChatHistory() {
    chatHistory = [];
    localStorage.removeItem(CHAT_KEY);
    showWelcome();
}

function buildAssistantHistory(data) {
    /* 把 AI 回答拼成给 LLM 的历史上下文: summary + sections evidence, 截断防爆. */
    if (!data) return "";
    let text = data.summary || "";
    if (data.sections && data.sections.length > 0) {
        text += data.sections.map((s) => `\n- ${s.evidence}`).join("");
    }
    return text.slice(0, 500);
}

function restoreChatFromHistory() {
    if (!chatHistory.length) { showWelcome(); return; }
    const area = $("chatArea");
    area.innerHTML = "";
    for (const msg of chatHistory) {
        if (msg.type === "user") {
            addMessage(msg.content, "user");
        } else if (msg.type === "ai") {
            const el = addMessage("", "ai");
            el.querySelector(".msg-text").appendChild(renderAnswer(msg.data));
        }
    }
}

/* ---------- Tab switching ---------- */
function switchTab(tab) {
    currentTab = tab;
    document.querySelectorAll(".tab-btn").forEach((btn) => {
        const active = btn.dataset.tab === tab;
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-selected", String(active));
    });
    document.querySelectorAll(".tab-content").forEach((el) => {
        el.classList.toggle("active", el.id === `tab-${tab}`);
    });
    if (tab === "training") {
        // Load data for the active training sub-tab
        const activeSub = document.querySelector("#tab-training .sub-tab-btn.active");
        const subtab = activeSub ? activeSub.dataset.subtab : "run-records";
        if (subtab === "run-records") {
            renderTrainingQuote();
            loadTrainingRecords();
            loadTrainingStats();
            loadTrainingChart();
        } else if (subtab === "strength") {
            loadStrengthRecords();
            loadStrengthStats();
        } else if (subtab === "warmup") {
            renderWarmupList();
            renderStretchList();
        } else if (subtab === "body") {
            loadBodyMetrics();
            loadBodyStats();
        } else if (subtab === "shoe") {
            loadShoes();
        }
    }
}

/* ---------- Sub-tab switching (generic, scoped to parent) ---------- */
function switchSubTab(parentId, subtab) {
    const parent = document.getElementById(parentId);
    if (!parent) return;
    parent.querySelectorAll(".sub-tab-btn").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.subtab === subtab);
    });
    parent.querySelectorAll(".sub-tab-content").forEach((el) => {
        el.classList.toggle("active", el.id === `subtab-${subtab}`);
    });
}

/* ---------- Chat / Q&A ---------- */
function addMessage(html, type) {
    const area = $("chatArea");
    const msg = document.createElement("div");
    msg.className = `message ${type}`;

    if (type === "ai") {
        const label = document.createElement("div");
        label.className = "msg-label";
        const dot = document.createElement("span");
        dot.className = "label-dot";
        label.appendChild(dot);
        label.appendChild(document.createTextNode("跑步AI教练"));
        msg.appendChild(label);

        const text = document.createElement("div");
        text.className = "msg-text";
        text.innerHTML = html;
        msg.appendChild(text);
    } else {
        msg.textContent = html;
    }

    area.appendChild(msg);
    area.scrollTop = area.scrollHeight;
    return msg;
}

function addLoadingMessage() {
    const area = $("chatArea");
    const msg = document.createElement("div");
    msg.className = "message ai loading";

    const label = document.createElement("div");
    label.className = "msg-label";
    const dot = document.createElement("span");
    dot.className = "label-dot";
    label.appendChild(dot);
    label.appendChild(document.createTextNode("正在查找相关资料"));
    msg.appendChild(label);

    const dots = document.createElement("div");
    dots.className = "loading-dots";
    for (let i = 0; i < 3; i++) {
        const s = document.createElement("span");
        dots.appendChild(s);
    }
    msg.appendChild(dots);

    area.appendChild(msg);
    area.scrollTop = area.scrollHeight;
    return msg;
}

function showWelcome() {
    const area = $("chatArea");
    area.innerHTML = "";
    const welcome = document.createElement("div");
    welcome.className = "welcome";
    welcome.innerHTML = `
        <span class="welcome-icon" aria-hidden="true">🏃</span>
        <h2>欢迎使用跑步AI教练</h2>
        <p>我已阅读 7 本专业跑步书籍，能基于你的问题智能检索并生成结构化回答。在「我的档案」中填写信息后，回答会更个性化。</p>
        <div class="example-questions">
            <button class="example-chip" data-q="如何提高配速">如何提高配速？</button>
            <button class="example-chip" data-q="什么是 VDOT">什么是 VDOT？</button>
            <button class="example-chip" data-q="跑前热身怎么做">跑前热身怎么做？</button>
            <button class="example-chip" data-q="跑步姿势">跑步姿势有哪些要点？</button>
            <button class="example-chip" data-q="如何预防跑步伤病">如何预防跑步伤病？</button>
        </div>
    `;
    area.appendChild(welcome);

    welcome.querySelectorAll(".example-chip").forEach((chip) => {
        chip.addEventListener("click", () => {
            $("questionInput").value = chip.dataset.q;
            sendQuestion();
        });
    });
}

function renderSearchResults(data) {
    const container = document.createElement("div");
    container.className = "search-results";

    const header = document.createElement("div");
    header.className = "results-header";
    header.textContent = `找到 ${data.total} 条相关结果`;
    container.appendChild(header);

    data.results.forEach((r) => {
        const card = document.createElement("div");
        card.className = "result-card";

        const source = document.createElement("div");
        source.className = "result-source";
        const bookName = document.createElement("span");
        bookName.className = "book-name";
        const badge = document.createElement("span");
        badge.className = "book-badge";
        bookName.appendChild(badge);
        bookName.appendChild(document.createTextNode(r.book_title));
        const pageTag = document.createElement("span");
        pageTag.className = "page-tag";
        pageTag.textContent = `第 ${r.page} 页`;
        source.appendChild(bookName);
        source.appendChild(pageTag);

        const excerpt = document.createElement("div");
        excerpt.className = "result-excerpt";
        excerpt.textContent = r.excerpt;

        const expand = document.createElement("button");
        expand.className = "result-expand";
        expand.textContent = "查看全文";
        expand.addEventListener("click", () => showFullPage(r.book_id, r.book_title, r.page));

        card.appendChild(source);
        card.appendChild(excerpt);
        card.appendChild(expand);
        container.appendChild(card);
    });

    return container;
}

function renderAnswer(data) {
    const container = document.createElement("div");
    container.className = "answer-container";

    // 1. 摘要 (Markdown 渲染)
    if (data.summary) {
        const summary = document.createElement("div");
        summary.className = "answer-summary markdown-body";
        summary.innerHTML = renderMarkdown(data.summary);
        container.appendChild(summary);
    }

    // 其余元信息 (主题/来源/个性化/操作栏/追问/搜索结果)
    appendAnswerMeta(container, data);

    return container;
}

function appendAnswerMeta(container, data) {
    // 0. 模式标签 (模板模式时提示)
    if (data.mode === "template") {
        const badge = document.createElement("span");
        badge.className = "mode-badge template";
        badge.textContent = "模板模式";
        container.appendChild(badge);
    }

    // 2. 主题标签
    if (data.topics && data.topics.length > 0) {
        const tags = document.createElement("div");
        tags.className = "topic-tags";
        data.topics.forEach((t) => {
            const tag = document.createElement("span");
            tag.className = "topic-tag";
            tag.textContent = t.name;
            tags.appendChild(tag);
        });
        container.appendChild(tags);
    }

    // 3. 分点论述 (Markdown 渲染)
    if (data.sections && data.sections.length > 0) {
        const points = document.createElement("div");
        points.className = "answer-points";
        data.sections.forEach((section) => {
            const point = document.createElement("div");
            point.className = "answer-point";

            const evidence = document.createElement("div");
            evidence.className = "point-evidence markdown-body";
            evidence.innerHTML = renderMarkdown(section.evidence);

            const source = document.createElement("button");
            source.className = "point-source";
            source.type = "button";
            const badge = document.createElement("span");
            badge.className = "book-badge";
            source.appendChild(badge);
            source.appendChild(document.createTextNode(
                `${section.source.book_title} · 第${section.source.page}页`
            ));
            source.addEventListener("click", () =>
                showFullPage(section.source.book_id, section.source.book_title, section.source.page)
            );

            point.appendChild(evidence);
            point.appendChild(source);
            points.appendChild(point);
        });
        container.appendChild(points);
    }

    // 3.5 参考来源独立区 (区别于分点来源, 流式模式主要靠这里展示来源)
    if (data.sources && data.sources.length > 0) {
        const srcDetails = document.createElement("details");
        srcDetails.className = "answer-sources-toggle";
        const srcSummary = document.createElement("summary");
        srcSummary.textContent = `参考来源 (${data.sources.length})`;
        srcDetails.appendChild(srcSummary);
        const srcList = document.createElement("div");
        srcList.className = "sources-list";
        data.sources.forEach((src) => {
            const btn = document.createElement("button");
            btn.className = "source-chip";
            btn.type = "button";
            const badge = document.createElement("span");
            badge.className = "book-badge";
            btn.appendChild(badge);
            btn.appendChild(document.createTextNode(
                `${src.book_title} · 第${src.page}页`
            ));
            btn.addEventListener("click", () =>
                showFullPage(src.book_id, src.book_title, src.page)
            );
            srcList.appendChild(btn);
        });
        srcDetails.appendChild(srcList);
        container.appendChild(srcDetails);
    }

    // 4. 个性化建议
    if (data.personalization) {
        const pers = document.createElement("div");
        pers.className = "answer-personalization";
        pers.textContent = data.personalization;
        container.appendChild(pers);
    }

    // 5. 无结果建议
    if (data.suggestions && data.suggestions.length > 0) {
        const sugg = document.createElement("div");
        sugg.className = "answer-suggestions";
        const title = document.createElement("strong");
        title.textContent = "建议：";
        sugg.appendChild(title);
        data.suggestions.forEach((s) => {
            const p = document.createElement("div");
            p.textContent = "· " + s;
            sugg.appendChild(p);
        });
        container.appendChild(sugg);
    }

    // 6. 操作按钮栏 (保存到待办)
    const actionBar = document.createElement("div");
    actionBar.className = "answer-actions";
    const saveBtn = document.createElement("button");
    saveBtn.className = "answer-action-btn";
    saveBtn.type = "button";
    saveBtn.innerHTML = "📝 保存到待办";
    saveBtn.addEventListener("click", () => saveAnswerToNote(data));
    actionBar.appendChild(saveBtn);
    container.appendChild(actionBar);

    // 7. 追问建议
    if (data.follow_ups && data.follow_ups.length > 0) {
        const chips = document.createElement("div");
        chips.className = "follow-up-chips";
        const label = document.createElement("span");
        label.className = "follow-up-label";
        label.textContent = "继续追问：";
        chips.appendChild(label);
        data.follow_ups.forEach((q) => {
            const chip = document.createElement("button");
            chip.className = "follow-up-chip";
            chip.type = "button";
            chip.textContent = q;
            chip.addEventListener("click", () => {
                $("questionInput").value = q;
                sendQuestion();
            });
            chips.appendChild(chip);
        });
        container.appendChild(chips);
    }

    // 8. 附带搜索结果折叠区
    if (data.search_results && data.search_results.length > 0) {
        const expand = document.createElement("details");
        expand.className = "answer-sources-toggle";
        const summary = document.createElement("summary");
        summary.textContent = `查看更多相关页面 (${data.search_results.length})`;
        expand.appendChild(summary);
        expand.appendChild(renderSearchResults({
            results: data.search_results,
            total: data.search_results.length,
        }));
        container.appendChild(expand);
    }
}

/* ---------- Save answer to note ---------- */
async function saveAnswerToNote(data) {
    const title = `AI教练建议 (${todayString()})`;
    let content = data.summary || "";
    if (data.sections && data.sections.length > 0) {
        const points = data.sections.map((s, i) =>
            `要点${i + 1}: ${s.evidence}${s.source.book_title ? ` (来源: ${s.source.book_title} 第${s.source.page}页)` : ""}`
        );
        content += "\n\n" + points.join("\n");
    }
    if (data.personalization) {
        content += "\n\n" + data.personalization;
    }

    try {
        const res = await fetch("/api/notes", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ title, content }),
        });
        if (!res.ok) throw new Error("保存失败");
        const note = await res.json();
        notes.push(note);
        renderNotes();
        showToast("已保存到训练待办");
    } catch (err) {
        showToast("保存失败: " + err.message);
    }
}

async function sendQuestion() {
    const input = $("questionInput");
    const query = input.value.trim();
    if (!query || isLoading) return;

    input.value = "";
    isLoading = true;
    $("sendBtn").disabled = true;

    // 如果是首次提问(当前显示欢迎页), 清空欢迎页
    const welcome = $("chatArea").querySelector(".welcome");
    if (welcome) $("chatArea").innerHTML = "";

    addMessage(query, "user");
    chatHistory.push({ type: "user", content: query });
    saveChatHistory();

    // 发送最近 6 条对话历史供 LLM 理解上下文 (assistant 拼上分点细节)
    const history = chatHistory
        .filter((m) => m.type === "user" || m.type === "ai")
        .slice(-7, -1)  // 排除刚加的当前问题, 取之前最多 6 条
        .map((m) => ({
            role: m.type === "user" ? "user" : "assistant",
            content: m.type === "user" ? m.content : buildAssistantHistory(m.data),
        }));

    // 先创建 AI 消息容器和 summary 元素 (带闪烁游标)
    const msg = addMessage("", "ai");
    const textEl = msg.querySelector(".msg-text");
    const summaryEl = document.createElement("div");
    summaryEl.className = "answer-summary markdown-body";
    summaryEl.innerHTML = '<span class="streaming-cursor">▍</span>';
    textEl.appendChild(summaryEl);

    let fullText = "";
    let doneData = null;

    try {
        const res = await fetch("/api/ask/stream", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ question: query, history }),
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buf = "";

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buf += decoder.decode(value, { stream: true });
            const lines = buf.split("\n");
            buf = lines.pop(); // 保留不完整的最后一行
            for (const line of lines) {
                const trimmed = line.trim();
                if (!trimmed.startsWith("data:")) continue;
                let evt;
                try {
                    evt = JSON.parse(trimmed.slice(5).trim());
                } catch {
                    continue;
                }
                if (evt.type === "delta") {
                    fullText += evt.content;
                    summaryEl.innerHTML =
                        renderMarkdown(fullText) +
                        '<span class="streaming-cursor">▍</span>';
                    $("chatArea").scrollTop = $("chatArea").scrollHeight;
                } else if (evt.type === "done") {
                    doneData = evt;
                }
            }
        }

        // 流结束, 移除游标, 用最终文本渲染 summary
        summaryEl.innerHTML = renderMarkdown(fullText);

        if (doneData) {
            // doneData.summary 已是 fullText, 统一用 fullText
            const finalData = { ...doneData, summary: fullText };
            appendAnswerMeta(textEl, finalData);
            chatHistory.push({ type: "ai", data: finalData });
        } else {
            chatHistory.push({ type: "ai", data: { summary: fullText, mode: "llm" } });
        }
        saveChatHistory();
    } catch (err) {
        summaryEl.innerHTML =
            `<div class="no-results">问答出错了：${escapeHtml(err.message)}。请确认服务是否正常运行。</div>`;
    } finally {
        isLoading = false;
        $("sendBtn").disabled = false;
        input.focus();
    }
}

/* ---------- Full page viewer ---------- */
async function showFullPage(bookId, bookTitle, page) {
    $("pageModalTitle").textContent = `${bookTitle} · 第 ${page} 页`;
    $("pageContent").innerHTML = '<span class="loading-text">加载中…</span>';
    openModal("pageModal");

    try {
        const res = await fetch(`/api/books/${encodeURIComponent(bookId)}/pages?page=${page}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        const meta = document.createElement("div");
        meta.className = "page-meta";
        meta.textContent = `${data.book_title} · 第 ${data.page} 页`;

        const content = document.createElement("div");
        content.textContent = data.content || "（该页无文字内容）";

        const container = $("pageContent");
        container.innerHTML = "";
        container.appendChild(meta);
        container.appendChild(content);
    } catch (err) {
        $("pageContent").innerHTML = `<span class="loading-text">加载失败：${escapeHtml(err.message)}</span>`;
    }
}

/* ---------- Notes (server-side sync) ---------- */
async function loadNotes() {
    try {
        const res = await fetch(`/api/notes?filter=${currentFilter}`);
        if (!res.ok) return;
        notes = await res.json();
        if (!Array.isArray(notes)) notes = [];

        // 首次迁移: 如果 localStorage 有旧笔记且服务器为空, 迁移上去 (仅 all 视图)
        if (currentFilter === "all") {
            const oldNotes = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
            if (oldNotes.length > 0 && notes.length === 0) {
                for (const note of oldNotes) {
                    await fetch("/api/notes", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ title: note.title || "", content: note.content || "" }),
                    });
                }
                localStorage.removeItem(STORAGE_KEY);
                const res2 = await fetch("/api/notes?filter=all");
                notes = await res2.json();
            }
        }
        renderNotes();
        switchNotesView();
    } catch {
        notes = [];
        renderNotes();
        switchNotesView();
    }
}

function renderNotes() {
    const list = $("notesList");
    const empty = $("notesEmpty");
    list.innerHTML = "";

    // 排序已由后端 list_all 完成, 此处直接使用
    const visibleNotes = notes;

    const pending = visibleNotes.filter(n => !n.completed).length;
    const done = visibleNotes.length - pending;
    const rate = visibleNotes.length > 0 ? Math.round((done / visibleNotes.length) * 100) : 0;
    $("noteCount").innerHTML = `<span class="stat-pending">${pending} 待办</span> · <span class="stat-done">${done} 已完成</span> · <span class="stat-rate">完成率 ${rate}%</span>`;
    empty.classList.toggle("hidden", visibleNotes.length > 0);

    visibleNotes.forEach((note) => {
        const card = document.createElement("div");
        card.className = "note-card" + (note.completed ? " note-completed" : "")
            + (selectMode && selectedIds.has(note.id) ? " selected" : "");

        // 勾选框: 多选模式用方形, 正常模式用圆形完成框
        const checkbox = document.createElement("div");
        if (selectMode) {
            checkbox.className = "note-select-box" + (selectedIds.has(note.id) ? " checked" : "");
            checkbox.innerHTML = selectedIds.has(note.id) ? "✓" : "";
            checkbox.addEventListener("click", (e) => {
                e.stopPropagation();
                toggleSelect(note.id);
            });
        } else {
            checkbox.className = "note-checkbox" + (note.completed ? " checked" : "");
            checkbox.innerHTML = note.completed ? "✓" : "";
            checkbox.addEventListener("click", async (e) => {
                e.stopPropagation();
                try {
                    const res = await fetch(`/api/notes/${encodeURIComponent(note.id)}/toggle`, { method: "PUT" });
                    if (!res.ok) throw new Error("操作失败");
                    const updated = await res.json();
                    const idx = notes.findIndex(n => n.id === note.id);
                    if (idx >= 0) notes[idx] = updated;
                    loadNotes();
                } catch (err) {
                    showToast("操作失败: " + err.message);
                }
            });
        }

        const body = document.createElement("div");
        body.className = "note-card-body";

        const header = document.createElement("div");
        header.className = "note-card-header";

        const titleWrap = document.createElement("div");
        titleWrap.className = "note-card-title-wrap";

        // 优先级色标
        const pri = note.priority || "normal";
        if (pri !== "normal") {
            const dot = document.createElement("span");
            dot.className = "priority-dot " + pri;
            dot.title = pri === "high" ? "高优先级" : "低优先级";
            titleWrap.appendChild(dot);
        }

        const title = document.createElement("span");
        title.className = "note-card-title";
        title.textContent = note.title || "无标题";
        titleWrap.appendChild(title);

        header.appendChild(titleWrap);

        // 到期日期提示
        const dateInfo = document.createElement("div");
        dateInfo.className = "note-card-date";
        if (note.due_date) {
            const dueDate = new Date(note.due_date + "T00:00:00");
            const today = new Date(todayString() + "T00:00:00");
            const diffDays = Math.round((dueDate - today) / 86400000);
            const dueTag = document.createElement("span");
            dueTag.className = "note-card-due";
            if (note.completed) {
                dueTag.textContent = note.due_date;
            } else if (diffDays < 0) {
                dueTag.className = "note-card-due overdue";
                dueTag.textContent = `逾期${-diffDays}天`;
            } else if (diffDays === 0) {
                dueTag.className = "note-card-due today";
                dueTag.textContent = "今天到期";
            } else if (diffDays === 1) {
                dueTag.textContent = "明天到期";
            } else {
                dueTag.textContent = `${note.due_date}到期`;
            }
            dateInfo.appendChild(dueTag);
            dateInfo.appendChild(document.createElement("br"));
        }
        const timeSpan = document.createElement("span");
        timeSpan.textContent = `${formatDate(note.updatedAt || note.date || todayString())} ${formatTime(note.updatedAt || "")}`.trim();
        dateInfo.appendChild(timeSpan);

        header.appendChild(dateInfo);

        const preview = document.createElement("div");
        preview.className = "note-card-preview";
        preview.textContent = note.content || "（空白待办）";

        const meta = document.createElement("div");
        meta.className = "note-card-meta";

        const chars = document.createElement("span");
        chars.className = "note-card-chars";
        chars.textContent = `${(note.content || "").length} 字`;

        const del = document.createElement("button");
        del.className = "note-card-delete";
        del.textContent = "删除";
        del.addEventListener("click", async (e) => {
            e.stopPropagation();
            if (confirm(`确定删除"${note.title || "无标题"}"吗？`)) {
                try {
                    await fetch(`/api/notes/${encodeURIComponent(note.id)}`, { method: "DELETE" });
                    notes = notes.filter((n) => n.id !== note.id);
                    renderNotes();
                    showToast("已删除");
                } catch (err) {
                    showToast("删除失败: " + err.message);
                }
            }
        });

        meta.appendChild(chars);
        meta.appendChild(del);

        body.appendChild(header);
        body.appendChild(preview);
        body.appendChild(meta);

        card.appendChild(checkbox);
        card.appendChild(body);

        if (selectMode) {
            card.addEventListener("click", () => toggleSelect(note.id));
        } else {
            card.addEventListener("click", () => openNoteEditor(note.id));
        }
        list.appendChild(card);
    });
}

function openNoteEditor(id) {
    editingNoteId = id || null;
    const note = id ? notes.find((n) => n.id === id) : null;

    $("modalTitle").textContent = note ? "编辑笔记" : "新建笔记";
    $("noteTitle").value = note ? note.title || "" : "";
    $("noteContent").value = note ? note.content || "" : "";
    $("noteDueDate").value = note ? (note.due_date || "") : "";
    selectedPriority = note ? (note.priority || "normal") : "normal";
    document.querySelectorAll("#priorityGroup .radio-btn").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.value === selectedPriority);
    });
    $("noteDelete").classList.toggle("hidden", !note);

    openModal("noteModal");
    setTimeout(() => $("noteTitle").focus(), 250);
}

async function saveCurrentNote() {
    const title = $("noteTitle").value.trim();
    const content = $("noteContent").value.trim();
    const dueDate = $("noteDueDate").value || null;
    const priority = document.querySelector("#priorityGroup .radio-btn.active")?.dataset.value || "normal";
    if (!title && !content) {
        closeModal("noteModal");
        return;
    }

    const payload = { title, content, due_date: dueDate, priority };

    try {
        if (editingNoteId) {
            // 更新
            const res = await fetch(`/api/notes/${encodeURIComponent(editingNoteId)}`, {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            if (!res.ok) throw new Error("保存失败");
            const updated = await res.json();
            const idx = notes.findIndex((n) => n.id === editingNoteId);
            if (idx >= 0) notes[idx] = updated;
        } else {
            // 新建
            const res = await fetch("/api/notes", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            if (!res.ok) throw new Error("保存失败");
            const created = await res.json();
            notes.push(created);
        }
        loadNotes();
        closeModal("noteModal");
        showToast("已保存");
    } catch (err) {
        showToast("保存失败: " + err.message);
    }
}

async function deleteCurrentNote() {
    if (!editingNoteId) return;
    const note = notes.find((n) => n.id === editingNoteId);
    if (note && confirm(`确定删除笔记"${note.title || "无标题"}"吗？`)) {
        try {
            await fetch(`/api/notes/${encodeURIComponent(editingNoteId)}`, { method: "DELETE" });
            notes = notes.filter((n) => n.id !== editingNoteId);
            renderNotes();
            closeModal("noteModal");
            showToast("已删除");
        } catch (err) {
            showToast("删除失败: " + err.message);
        }
    } else {
        closeModal("noteModal");
    }
}

function exportNotes() {
    if (notes.length === 0) {
        alert("还没有可导出的笔记。");
        return;
    }
    const blob = new Blob([JSON.stringify(notes, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `跑步教练笔记_${todayString()}.json`;
    a.click();
    URL.revokeObjectURL(url);
}

/* ---------- Multi-select mode ---------- */
function enterSelectMode() {
    selectMode = true;
    selectedIds.clear();
    $("selectActionBar").classList.remove("hidden");
    $("selectModeBtn").textContent = "退出多选";
    renderNotes();
    updateSelectCount();
}

function exitSelectMode() {
    selectMode = false;
    selectedIds.clear();
    $("selectActionBar").classList.add("hidden");
    $("selectModeBtn").textContent = "多选";
    renderNotes();
}

function toggleSelect(id) {
    if (selectedIds.has(id)) {
        selectedIds.delete(id);
    } else {
        selectedIds.add(id);
    }
    renderNotes();
    updateSelectCount();
}

function updateSelectCount() {
    $("selectCount").textContent = `已选 ${selectedIds.size} 条`;
}

function selectAllNotes() {
    notes.forEach(n => selectedIds.add(n.id));
    renderNotes();
    updateSelectCount();
}

function invertSelection() {
    const newSet = new Set();
    notes.forEach(n => {
        if (!selectedIds.has(n.id)) newSet.add(n.id);
    });
    selectedIds = newSet;
    renderNotes();
    updateSelectCount();
}

async function batchDelete() {
    if (selectedIds.size === 0) {
        showToast("请先选择待办");
        return;
    }
    if (!confirm(`确定删除选中的 ${selectedIds.size} 条待办吗？`)) return;
    try {
        const res = await fetch("/api/notes/batch-delete", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ids: [...selectedIds] }),
        });
        if (!res.ok) throw new Error("删除失败");
        const data = await res.json();
        showToast(`已删除 ${data.deleted} 条`);
        exitSelectMode();
        loadNotes();
    } catch (err) {
        showToast("删除失败: " + err.message);
    }
}

/* ---------- Calendar views ---------- */
function switchNotesView() {
    const showList = currentView === "list";
    const showMonth = currentView === "month";
    const showWeek = currentView === "week";
    $("notesList").classList.toggle("hidden", !showList);
    $("notesEmpty").classList.toggle("hidden", !showList || notes.length > 0);
    $("monthCalendar").classList.toggle("hidden", !showMonth);
    $("weekTimeline").classList.toggle("hidden", !showWeek);
    $("notesFilter").classList.toggle("hidden", !showList);
    document.querySelector(".quick-add-bar").classList.toggle("hidden", !showList);

    if (showMonth) renderMonthCalendar();
    if (showWeek) renderWeekTimeline();
}

function renderMonthCalendar() {
    const container = $("monthCalendar");
    const monthNames = ["1月","2月","3月","4月","5月","6月","7月","8月","9月","10月","11月","12月"];
    const weekDays = ["日","一","二","三","四","五","六"];

    // 按 due_date 分组待办
    const notesByDate = {};
    notes.forEach(n => {
        const d = n.due_date || n.date;
        if (d) {
            if (!notesByDate[d]) notesByDate[d] = [];
            notesByDate[d].push(n);
        }
    });

    const today = todayString();
    const firstDay = new Date(calendarYear, calendarMonth, 1);
    const startWeekday = firstDay.getDay();
    const daysInMonth = new Date(calendarYear, calendarMonth + 1, 0).getDate();
    const prevMonthDays = new Date(calendarYear, calendarMonth, 0).getDate();

    let html = `
        <div class="cal-header">
            <button class="cal-nav-btn" id="prevMonth" type="button">&#8249;</button>
            <span class="cal-title">${calendarYear}年 ${monthNames[calendarMonth]}</span>
            <button class="cal-nav-btn" id="nextMonth" type="button">&#8250;</button>
        </div>
        <div class="cal-weekdays">`;
    weekDays.forEach(d => { html += `<span class="cal-weekday">${d}</span>`; });
    html += `</div><div class="cal-grid">`;

    for (let i = startWeekday - 1; i >= 0; i--) {
        html += `<div class="cal-day other-month"><span class="cal-day-num">${prevMonthDays - i}</span></div>`;
    }
    for (let d = 1; d <= daysInMonth; d++) {
        const dateStr = `${calendarYear}-${String(calendarMonth + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
        const dayNotes = notesByDate[dateStr] || [];
        const isToday = dateStr === today;
        const hasHigh = dayNotes.some(n => n.priority === "high");
        const hasNormal = dayNotes.some(n => n.priority === "normal" || !n.priority);
        const hasLow = dayNotes.some(n => n.priority === "low");
        const allDone = dayNotes.length > 0 && dayNotes.every(n => n.completed);

        html += `<div class="cal-day${isToday ? " today" : ""}" data-date="${dateStr}">`;
        html += `<span class="cal-day-num">${d}</span>`;
        if (dayNotes.length > 0) {
            html += `<div class="cal-dots">`;
            if (hasHigh) html += `<span class="cal-dot high"></span>`;
            if (hasNormal) html += `<span class="cal-dot normal"></span>`;
            if (hasLow) html += `<span class="cal-dot low"></span>`;
            html += `</div>`;
            const firstTitle = (dayNotes[0].title || "").slice(0, 6);
            html += `<div class="cal-day-preview ${allDone ? "done" : ""}">${escapeHtml(firstTitle)}</div>`;
            if (dayNotes.length > 1) {
                html += `<span class="cal-day-count">+${dayNotes.length - 1}</span>`;
            }
        }
        html += `</div>`;
    }
    const totalCells = startWeekday + daysInMonth;
    const remaining = (7 - (totalCells % 7)) % 7;
    for (let d = 1; d <= remaining; d++) {
        html += `<div class="cal-day other-month"><span class="cal-day-num">${d}</span></div>`;
    }
    html += `</div>`;

    container.innerHTML = html;

    $("prevMonth").addEventListener("click", () => {
        calendarMonth--;
        if (calendarMonth < 0) { calendarMonth = 11; calendarYear--; }
        renderMonthCalendar();
    });
    $("nextMonth").addEventListener("click", () => {
        calendarMonth++;
        if (calendarMonth > 11) { calendarMonth = 0; calendarYear++; }
        renderMonthCalendar();
    });

    container.querySelectorAll(".cal-day[data-date]").forEach(el => {
        el.addEventListener("click", () => {
            showDayNotes(el.dataset.date, el);
        });
    });
}

function showDayNotes(date, anchorEl) {
    document.querySelectorAll(".cal-day-popup").forEach(p => p.remove());
    const dayNotes = notes.filter(n => (n.due_date || n.date) === date);

    const popup = document.createElement("div");
    popup.className = "cal-day-popup";
    const dateLabel = `${parseInt(date.slice(5, 7))}月${parseInt(date.slice(8, 10))}日`;
    popup.innerHTML = `<div class="popup-date">${dateLabel}</div>`;

    if (dayNotes.length === 0) {
        // 空日期 — 显示新建按钮
        const createBtn = document.createElement("div");
        createBtn.className = "popup-create-btn";
        createBtn.innerHTML = `＋ 在${dateLabel}新建待办`;
        createBtn.addEventListener("click", () => {
            document.querySelectorAll(".cal-day-popup").forEach(p => p.remove());
            openNoteEditorWithDate(date);
        });
        popup.appendChild(createBtn);
    } else {
        dayNotes.forEach(n => {
            const item = document.createElement("div");
            item.className = "popup-note" + (n.completed ? " done" : "");
            const dot = n.priority === "high" ? "high" : n.priority === "low" ? "low" : "normal";
            item.innerHTML = `<span class="cal-dot ${dot}"></span><span class="popup-note-title">${escapeHtml(n.title || "无标题")}</span>`;
            item.addEventListener("click", () => {
                document.querySelectorAll(".cal-day-popup").forEach(p => p.remove());
                openNoteEditor(n.id);
            });
            popup.appendChild(item);
        });
        // 底部也加一个新建按钮
        const createBtn = document.createElement("div");
        createBtn.className = "popup-create-btn";
        createBtn.innerHTML = `＋ 新建待办`;
        createBtn.addEventListener("click", () => {
            document.querySelectorAll(".cal-day-popup").forEach(p => p.remove());
            openNoteEditorWithDate(date);
        });
        popup.appendChild(createBtn);
    }

    anchorEl.appendChild(popup);

    setTimeout(() => {
        document.addEventListener("click", function close(e) {
            if (!popup.contains(e.target)) {
                popup.remove();
                document.removeEventListener("click", close);
            }
        });
    }, 0);
}

function openNoteEditorWithDate(date) {
    editingNoteId = null;
    $("modalTitle").textContent = "新建待办";
    $("noteTitle").value = "";
    $("noteContent").value = "";
    $("noteDueDate").value = date || "";
    selectedPriority = "normal";
    document.querySelectorAll("#priorityGroup .radio-btn").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.value === selectedPriority);
    });
    $("noteDelete").classList.add("hidden");
    openModal("noteModal");
    setTimeout(() => $("noteTitle").focus(), 250);
}

function renderWeekTimeline() {
    const container = $("weekTimeline");
    const today = new Date();
    const todayDay = today.getDay();
    const weekStart = new Date(today);
    weekStart.setDate(today.getDate() - todayDay);

    const weekDays = ["周日","周一","周二","周三","周四","周五","周六"];
    const todayStr = todayString();

    const notesByDate = {};
    notes.forEach(n => {
        const d = n.due_date || n.date;
        if (d) {
            if (!notesByDate[d]) notesByDate[d] = [];
            notesByDate[d].push(n);
        }
    });

    let html = '<div class="week-timeline">';
    for (let i = 0; i < 7; i++) {
        const d = new Date(weekStart);
        d.setDate(weekStart.getDate() + i);
        const dateStr = `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;
        const dayNotes = notesByDate[dateStr] || [];
        const isToday = dateStr === todayStr;
        const dayNum = d.getDate();
        const pending = dayNotes.filter(n => !n.completed).length;

        html += `<div class="week-day${isToday ? " today" : ""}">`;
        html += `<div class="week-day-header">`;
        html += `<div class="week-day-label"><span class="week-day-name">${weekDays[i]}</span><span class="week-day-date">${dayNum}日</span></div>`;
        if (dayNotes.length > 0) {
            html += `<span class="week-day-badge">${pending > 0 ? pending + "待办" : "全部完成"}</span>`;
        }
        html += `</div>`;

        if (dayNotes.length > 0) {
            html += '<div class="week-day-notes">';
            dayNotes.forEach(n => {
                const dotClass = n.priority === "high" ? "high" : n.priority === "low" ? "low" : "normal";
                html += `<div class="week-note${n.completed ? " done" : ""}" data-note-id="${n.id}">`;
                html += `<span class="cal-dot ${dotClass}"></span>`;
                html += `<div class="week-note-content">`;
                html += `<div class="week-note-title">${escapeHtml(n.title || "无标题")}</div>`;
                if (n.content) {
                    html += `<div class="week-note-preview">${escapeHtml(n.content.slice(0, 60))}</div>`;
                }
                html += `</div></div>`;
            });
            html += '</div>';
        } else {
            html += `<div class="week-day-empty clickable" data-date="${dateStr}">＋ 点击创建</div>`;
        }
        html += `</div>`;
    }
    html += '</div>';

    container.innerHTML = html;

    container.querySelectorAll(".week-note[data-note-id]").forEach(el => {
        el.addEventListener("click", () => openNoteEditor(el.dataset.noteId));
    });
    container.querySelectorAll(".week-day-empty.clickable").forEach(el => {
        el.addEventListener("click", () => openNoteEditorWithDate(el.dataset.date));
    });
}

/* ---------- AI Plan Generator ---------- */
function openPlanGenerator() {
    $("planTextInput").value = "";
    $("planStartDate").value = todayString();
    openModal("planModal");
    setTimeout(() => $("planTextInput").focus(), 250);
}

async function generatePlanFromText() {
    const planText = $("planTextInput").value.trim();
    const startDate = $("planStartDate").value || todayString();

    if (!planText) {
        showToast("请输入训练计划内容");
        return;
    }

    const btn = $("planModalGenerate");
    btn.disabled = true;
    btn.textContent = "AI 解析中…";

    try {
        const res = await fetch("/api/notes/generate-plan", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ plan_text: planText, start_date: startDate }),
        });
        const data = await res.json();

        if (!data.ok) {
            showToast(data.error || "生成失败");
            return;
        }

        closeModal("planModal");
        // 切到全部视图, 确保新生成的待办可见
        currentFilter = "all";
        document.querySelectorAll(".filter-btn").forEach((b) => {
            b.classList.toggle("active", b.dataset.filter === "all");
        });
        await loadNotes();
        showToast(`已生成 ${data.count} 条训练待办`);
    } catch (err) {
        showToast("生成失败: " + err.message);
    } finally {
        btn.disabled = false;
        btn.textContent = "生成待办";
    }
}

/* ---------- Profile ---------- */
let selectedLevel = "";

function parseTimeToSeconds(text) {
    if (!text || !text.trim()) return 0;
    const parts = text.trim().split(/[:：]/).map((s) => parseInt(s, 10));
    if (parts.some(isNaN)) return 0;
    if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
    if (parts.length === 2) return parts[0] * 60 + parts[1];
    return parts[0] || 0;
}

function secondsToTime(seconds) {
    if (!seconds || seconds <= 0) return "";
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = seconds % 60;
    if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    return `${m}:${String(s).padStart(2, "0")}`;
}

async function loadProfile() {
    try {
        const res = await fetch("/api/profile");
        if (!res.ok) return;
        const data = await res.json();
        fillProfileForm(data);
        updateProfileStatus(data);
    } catch {
        /* 静默失败 */
    }
}

function fillProfileForm(data) {
    selectedLevel = data.level || "初级";
    document.querySelectorAll("#levelGroup .radio-btn").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.value === selectedLevel);
    });
    // 性别
    const gender = data.gender || "";
    document.querySelectorAll("#genderGroup .radio-btn").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.value === gender);
    });
    $("profileAge").value = data.age || "";
    $("profileHeight").value = data.height_cm || "";
    $("profileWeight").value = data.weight_kg || "";
    $("profileRestingHr").value = data.resting_hr || "";
    $("profileMaxHr").value = data.max_hr || "";
    $("profileHrZone").value = data.hr_zone_preference || "";
    $("profileEvent").value = data.event || "";
    $("pb5K").value = data.pb ? secondsToTime(data.pb["5K"]) : "";
    $("pb10K").value = data.pb ? secondsToTime(data.pb["10K"]) : "";
    $("pbHalf").value = data.pb ? secondsToTime(data.pb["半马"]) : "";
    $("pbFull").value = data.pb ? secondsToTime(data.pb["全马"]) : "";
    $("profileMileage").value = data.weekly_mileage || "";
    $("profileDays").value = data.training_days || "";
    $("profileLongest").value = data.longest_run || "";
    $("profileYears").value = data.running_years || "";
    $("profileGoal").value = data.goal || "";
    $("profileInjury").value = (data.injury_history || []).join(", ");
    updateBmiDisplay();
}

function updateBmiDisplay() {
    const h = parseFloat($("profileHeight").value);
    const w = parseFloat($("profileWeight").value);
    const bmiEl = $("profileBmi");
    const tagEl = $("bmiDisplay");
    if (h > 0 && w > 0) {
        const bmi = (w / Math.pow(h / 100, 2)).toFixed(1);
        bmiEl.value = bmi;
        const v = parseFloat(bmi);
        let label = "", color = "";
        if (v < 18.5) { label = "偏瘦"; color = "#9A9A9A"; }
        else if (v < 24) { label = "正常"; color = "#7A7A7A"; }
        else if (v < 28) { label = "偏胖"; color = "#8C8C8C"; }
        else { label = "肥胖"; color = "#6A6A6A"; }
        tagEl.textContent = label;
        tagEl.style.color = color;
    } else {
        bmiEl.value = "";
        tagEl.textContent = "";
    }
}

function collectProfileForm() {
    const injuryText = $("profileInjury").value.trim();
    const pb = {};
    const pb5k = parseTimeToSeconds($("pb5K").value);
    const pb10k = parseTimeToSeconds($("pb10K").value);
    const pbHalf = parseTimeToSeconds($("pbHalf").value);
    const pbFull = parseTimeToSeconds($("pbFull").value);
    if (pb5k > 0) pb["5K"] = pb5k;
    if (pb10k > 0) pb["10K"] = pb10k;
    if (pbHalf > 0) pb["半马"] = pbHalf;
    if (pbFull > 0) pb["全马"] = pbFull;

    return {
        level: selectedLevel || "初级",
        gender: document.querySelector("#genderGroup .radio-btn.active")?.dataset.value || "",
        age: parseInt($("profileAge").value) || 0,
        height_cm: parseFloat($("profileHeight").value) || 0,
        weight_kg: parseFloat($("profileWeight").value) || 0,
        resting_hr: parseInt($("profileRestingHr").value) || 0,
        max_hr: parseInt($("profileMaxHr").value) || 0,
        hr_zone_preference: $("profileHrZone").value,
        event: $("profileEvent").value,
        pb: pb,
        weekly_mileage: parseFloat($("profileMileage").value) || 0,
        training_days: parseInt($("profileDays").value) || 0,
        longest_run: parseFloat($("profileLongest").value) || 0,
        running_years: parseFloat($("profileYears").value) || 0,
        goal: $("profileGoal").value.trim(),
        injury_history: injuryText
            ? injuryText.split(/[,，]/).map((s) => s.trim()).filter(Boolean)
            : [],
    };
}

function updateProfileStatus(data) {
    const status = $("profileStatus");
    if (data.weekly_mileage > 0 || data.goal || (data.pb && Object.keys(data.pb).length > 0)) {
        const parts = [data.level];
        if (data.event) parts.push(data.event);
        if (data.weekly_mileage > 0) parts.push(`周跑量${data.weekly_mileage}km`);
        if (data.goal) parts.push(`目标: ${data.goal}`);
        status.textContent = parts.join(" · ");
    } else {
        status.textContent = "未设置档案";
    }
}

async function saveProfile() {
    const data = collectProfileForm();
    try {
        const res = await fetch("/api/profile", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(data),
        });
        if (!res.ok) throw new Error("保存失败");
        const result = await res.json();
        fillProfileForm(result);
        updateProfileStatus(result);
        showToast("档案已保存");
    } catch (err) {
        showToast("保存失败: " + err.message);
    }
}

/* ---------- LLM Config ---------- */
async function loadLLMConfig() {
    try {
        const res = await fetch("/api/llm-config");
        if (!res.ok) return;
        const data = await res.json();

        // 填充服务商下拉
        const presetSelect = $("llmPreset");
        presetSelect.innerHTML = '<option value="">选择服务商自动填充</option>';
        if (data.presets) {
            data.presets.forEach((p) => {
                const opt = document.createElement("option");
                opt.value = p.name;
                opt.textContent = p.name;
                opt.dataset.url = p.url;
                opt.dataset.model = p.model;
                presetSelect.appendChild(opt);
            });
        }

        if (data.configured) {
            $("llmUrl").value = data.url || "";
            $("llmKey").value = "";
            $("llmKey").placeholder = "已保存 (输入新Key可替换)";
            $("llmModel").value = data.model || "";
            $("llmStatus").textContent = `已配置: ${data.model || "未知模型"}`;
            $("llmStatus").classList.add("active");
            $("llmDeleteBtn").classList.remove("hidden");
        } else {
            $("llmStatus").textContent = "未配置 (使用模板模式)";
            $("llmStatus").classList.remove("active");
            $("llmDeleteBtn").classList.add("hidden");
        }
    } catch {
        /* 静默失败 */
    }
}

async function saveLLMConfig() {
    const url = $("llmUrl").value.trim();
    const key = $("llmKey").value.trim();
    const model = $("llmModel").value.trim();

    if (!url && !key && !model) {
        showToast("请至少填写一项");
        return;
    }

    try {
        const res = await fetch("/api/llm-config", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ url, api_key: key, model }),
        });
        if (!res.ok) {
            const err = await res.json();
            showToast(err.message || "保存失败");
            return;
        }
        const data = await res.json();
        showToast(data.message || "配置已保存");
        loadLLMConfig();
    } catch (err) {
        showToast("保存失败: " + err.message);
    }
}

async function testLLMConfig() {
    const url = $("llmUrl").value.trim();
    const key = $("llmKey").value.trim();
    const model = $("llmModel").value.trim();

    $("llmTestBtn").disabled = true;
    $("llmTestBtn").textContent = "测试中…";

    try {
        const res = await fetch("/api/llm-config/test", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ url, api_key: key, model }),
        });
        const data = await res.json();
        showToast(data.message);
    } catch (err) {
        showToast("测试失败: " + err.message);
    } finally {
        $("llmTestBtn").disabled = false;
        $("llmTestBtn").textContent = "测试连接";
    }
}

async function deleteLLMConfig() {
    if (!confirm("确定删除 LLM 配置吗? 将切换回模板模式。")) return;
    try {
        const res = await fetch("/api/llm-config", { method: "DELETE" });
        if (!res.ok) throw new Error("删除失败");
        showToast("已切换到模板模式");
        $("llmUrl").value = "";
        $("llmKey").value = "";
        $("llmModel").value = "";
        loadLLMConfig();
    } catch (err) {
        showToast("删除失败: " + err.message);
    }
}

/* ---------- Toast ---------- */
function showToast(msg) {
    const existing = document.querySelector(".toast");
    if (existing) existing.remove();
    const toast = document.createElement("div");
    toast.className = "toast";
    toast.textContent = msg;
    document.body.appendChild(toast);
    setTimeout(() => toast.remove(), 2500);
}

/* ---------- Modals ---------- */
function openModal(id) {
    $(id).classList.add("open");
}

function closeModal(id) {
    $(id).classList.remove("open");
}

/* ---------- Init ---------- */
function init() {
    // Tabs
    document.querySelectorAll(".tab-btn").forEach((btn) => {
        btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    // Q&A
    loadChatHistory();
    if (chatHistory.length > 0) {
        restoreChatFromHistory();
    } else {
        showWelcome();
    }
    $("sendBtn").addEventListener("click", sendQuestion);
    $("questionInput").addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
            e.preventDefault();
            sendQuestion();
        }
    });
    $("clearChatBtn").addEventListener("click", () => {
        if (chatHistory.length === 0) return;
        if (confirm("确定清除所有对话记录吗？")) clearChatHistory();
    });

    // Notes
    loadNotes();
    $("addNoteBtn").addEventListener("click", () => openNoteEditor(null));
    $("exportNotesBtn").addEventListener("click", exportNotes);
    $("exportBtn").addEventListener("click", exportNotes);
    $("planGenBtn").addEventListener("click", openPlanGenerator);
    $("planModalGenerate").addEventListener("click", generatePlanFromText);
    $("planModalClose").addEventListener("click", () => closeModal("planModal"));
    $("planModalCancel").addEventListener("click", () => closeModal("planModal"));
    // 多选模式
    $("selectModeBtn").addEventListener("click", () => {
        selectMode ? exitSelectMode() : enterSelectMode();
    });
    $("selectAllBtn").addEventListener("click", selectAllNotes);
    $("invertBtn").addEventListener("click", invertSelection);
    $("batchDeleteBtn").addEventListener("click", batchDelete);
    $("cancelSelectBtn").addEventListener("click", exitSelectMode);

    // 待办筛选标签
    document.querySelectorAll(".filter-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            document.querySelectorAll(".filter-btn").forEach((b) => b.classList.remove("active"));
            btn.classList.add("active");
            currentFilter = btn.dataset.filter;
            loadNotes();
        });
    });

    // 视图切换 (列表/月历/周历)
    document.querySelectorAll(".view-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            document.querySelectorAll(".view-btn").forEach(b => b.classList.remove("active"));
            btn.classList.add("active");
            currentView = btn.dataset.view;
            switchNotesView();
        });
    });

    // 快速添加待办 (回车创建, 默认今天到期)
    $("quickNoteInput").addEventListener("keydown", async (e) => {
        if (e.key !== "Enter") return;
        const val = e.target.value.trim();
        if (!val) return;
        try {
            const res = await fetch("/api/notes", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    title: val,
                    content: "",
                    due_date: todayString(),
                    priority: "normal",
                }),
            });
            if (!res.ok) throw new Error("创建失败");
            e.target.value = "";
            loadNotes();
            showToast("已添加");
        } catch (err) {
            showToast("添加失败: " + err.message);
        }
    });

    // 优先级选择 (笔记 modal 内)
    document.querySelectorAll("#priorityGroup .radio-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            selectedPriority = btn.dataset.value;
            document.querySelectorAll("#priorityGroup .radio-btn").forEach((b) => {
                b.classList.toggle("active", b === btn);
            });
        });
    });

    // Profile
    document.querySelectorAll("#levelGroup .radio-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            selectedLevel = btn.dataset.value;
            document.querySelectorAll("#levelGroup .radio-btn").forEach((b) => {
                b.classList.toggle("active", b === btn);
            });
        });
    });
    // Gender radio
    document.querySelectorAll("#genderGroup .radio-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            document.querySelectorAll("#genderGroup .radio-btn").forEach((b) => {
                b.classList.toggle("active", b === btn);
            });
        });
    });
    // BMI auto-calc
    $("profileHeight").addEventListener("input", updateBmiDisplay);
    $("profileWeight").addEventListener("input", updateBmiDisplay);
    $("saveProfileBtn").addEventListener("click", saveProfile);
    loadProfile();

    // Sub-tabs (profile + training) — scoped to parent tab
    document.querySelectorAll(".sub-tab-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            const parent = btn.closest(".tab-content");
            const parentId = parent ? parent.id : "tab-profile";
            const subtab = btn.dataset.subtab;
            switchSubTab(parentId, subtab);
            // 懒加载
            if (parentId === "tab-training") {
                if (subtab === "run-records") {
                    renderTrainingQuote();
                    loadTrainingRecords();
                    loadTrainingStats();
                    loadTrainingChart();
                } else if (subtab === "strength") {
                    loadStrengthRecords();
                    loadStrengthStats();
                } else if (subtab === "warmup") {
                    renderWarmupList();
                    renderStretchList();
                }
            } else if (parentId === "tab-profile") {
                if (subtab === "body") { loadBodyMetrics(); loadBodyStats(); }
                else if (subtab === "shoe") loadShoes();
            }
        });
    });

    // LLM config
    loadLLMConfig();
    $("llmPreset").addEventListener("change", (e) => {
        const opt = e.target.selectedOptions[0];
        if (opt && opt.dataset.url) {
            $("llmUrl").value = opt.dataset.url;
            $("llmModel").value = opt.dataset.model;
        }
    });
    $("llmSaveBtn").addEventListener("click", saveLLMConfig);
    $("llmTestBtn").addEventListener("click", testLLMConfig);
    $("llmDeleteBtn").addEventListener("click", deleteLLMConfig);

    // Note modal
    $("modalClose").addEventListener("click", () => closeModal("noteModal"));
    $("modalCancel").addEventListener("click", () => closeModal("noteModal"));
    $("modalSave").addEventListener("click", saveCurrentNote);
    $("noteDelete").addEventListener("click", deleteCurrentNote);
    $("noteTitle").addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
            e.preventDefault();
            $("noteContent").focus();
        }
    });

    // Page modal
    $("pageModalClose").addEventListener("click", () => closeModal("pageModal"));

    // Overlay click closes
    document.querySelectorAll(".modal-overlay").forEach((overlay) => {
        overlay.addEventListener("click", (e) => {
            if (e.target === overlay) closeModal(overlay.id);
        });
    });

    // Escape closes modals
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
            closeModal("pageModal");
            closeModal("noteModal");
            closeModal("planModal");
            closeModal("recordModal");
            closeModal("strengthModal");
        }
    });

    // Training records
    $("addRecordBtn").addEventListener("click", () => openRecordEditor(null));
    $("recordModalClose").addEventListener("click", () => closeModal("recordModal"));
    $("recordModalCancel").addEventListener("click", () => closeModal("recordModal"));
    $("recordModalSave").addEventListener("click", saveCurrentRecord);
    $("recordDelete").addEventListener("click", deleteCurrentRecord);
    $("recordDistance").addEventListener("input", updatePacePreview);
    $("recordDurationMin").addEventListener("input", updatePacePreview);
    $("recordDurationSec").addEventListener("input", updatePacePreview);

    // Strength training events
    $("addStrengthBtn").addEventListener("click", () => openStrengthEditor(null));
    $("strengthModalClose").addEventListener("click", () => closeModal("strengthModal"));
    $("strengthModalCancel").addEventListener("click", () => closeModal("strengthModal"));
    $("strengthModalSave").addEventListener("click", saveCurrentStrength);
    $("strengthDelete").addEventListener("click", deleteCurrentStrength);
    $("strengthSets").addEventListener("input", updateVolumePreview);
    $("strengthReps").addEventListener("input", updateVolumePreview);
    $("strengthWeight").addEventListener("input", updateVolumePreview);

    // Body metrics events
    $("addMetricBtn").addEventListener("click", () => openMetricEditor(null));
    $("metricModalClose").addEventListener("click", () => closeModal("metricModal"));
    $("metricModalCancel").addEventListener("click", () => closeModal("metricModal"));
    $("metricModalSave").addEventListener("click", saveCurrentMetric);
    $("metricDelete").addEventListener("click", deleteCurrentMetric);

    // Shoe events
    $("addShoeBtn").addEventListener("click", () => openShoeEditor(null));
    $("shoeModalClose").addEventListener("click", () => closeModal("shoeModal"));
    $("shoeModalCancel").addEventListener("click", () => closeModal("shoeModal"));
    $("shoeModalSave").addEventListener("click", saveCurrentShoe);
    $("shoeDelete").addEventListener("click", deleteCurrentShoe);
}

/* ===== Training Records ===== */
let trainingRecords = [];
let editingRecordId = null;

const RUN_TYPE_LABELS = {
    easy: "轻松跑", tempo: "节奏跑", interval: "间歇跑",
    long: "长距离", race: "比赛", recovery: "恢复跑", other: "其他",
};
const FEELING_LABELS = {
    great: "很棒", good: "不错", ok: "一般", tired: "疲劳", bad: "很差",
};
const WEATHER_LABELS = {
    sunny: "晴天", cloudy: "阴天", rainy: "雨天",
    windy: "大风", cold: "寒冷", hot: "炎热",
};

function formatPace(secPerKm) {
    if (!secPerKm || secPerKm <= 0) return "--";
    const m = Math.floor(secPerKm / 60);
    const s = Math.round(secPerKm % 60);
    return `${m}:${String(s).padStart(2, "0")}`;
}

function formatDuration(min, sec) {
    return `${min || 0}:${String(sec || 0).padStart(2, "0")}`;
}

function formatDateLabel(dateStr) {
    if (!dateStr) return "";
    const d = new Date(dateStr);
    return `${d.getMonth() + 1}月${d.getDate()}日`;
}

async function loadTrainingRecords() {
    try {
        const res = await fetch("/api/training-records?filter=all");
        if (!res.ok) throw new Error("加载失败");
        trainingRecords = await res.json();
        renderTrainingRecords();
    } catch (err) {
        console.error("loadTrainingRecords:", err);
    }
}

async function loadTrainingStats() {
    try {
        const res = await fetch("/api/training-records/stats?period=week");
        if (!res.ok) throw new Error("加载失败");
        const stats = await res.json();
        renderTrainingStats(stats);
    } catch (err) {
        console.error("loadTrainingStats:", err);
    }
}

async function loadTrainingChart() {
    try {
        const res = await fetch("/api/training-records/chart?weeks=4");
        if (!res.ok) throw new Error("加载失败");
        const data = await res.json();
        renderTrainingChart(data);
    } catch (err) {
        console.error("loadTrainingChart:", err);
    }
}

function renderTrainingStats(stats) {
    const el = $("trainingStats");
    if (!el) return;
    const streakClass = stats.streak_days >= 3 ? " streak-active" : "";
    el.innerHTML = `
        <div class="stat-card">
            <div class="stat-card-icon">📏</div>
            <div class="stat-card-value">${stats.total_distance_km}</div>
            <div class="stat-card-label">本周公里</div>
        </div>
        <div class="stat-card">
            <div class="stat-card-icon">🏃</div>
            <div class="stat-card-value">${stats.total_runs}</div>
            <div class="stat-card-label">训练次数</div>
        </div>
        <div class="stat-card">
            <div class="stat-card-icon">⚡</div>
            <div class="stat-card-value">${formatPace(stats.avg_pace_sec)}</div>
            <div class="stat-card-label">平均配速</div>
        </div>
        <div class="stat-card streak-card${streakClass}">
            <div class="stat-card-icon">🔥</div>
            <div class="stat-card-value">${stats.streak_days}</div>
            <div class="stat-card-label">连续天</div>
        </div>
    `;
}

function renderTrainingChart(data) {
    const el = $("trainingChart");
    if (!el || !data || data.length === 0) return;
    const maxDist = Math.max(...data.map(d => d.distance_km), 1);
    el.innerHTML = data.map(d => {
        const heightPct = Math.max((d.distance_km / maxDist) * 100, 5);
        return `
            <div class="chart-bar" style="height: ${heightPct}%">
                <div class="chart-bar-value">${d.distance_km}</div>
                <div class="chart-bar-label">${d.week_label}</div>
            </div>
        `;
    }).join("");
}

function renderTrainingRecords() {
    const list = $("trainingList");
    const empty = $("trainingEmpty");
    if (!list || !empty) return;

    // PR 和徽章始终渲染（即使无数据也显示锁定状态）
    renderTrainingPR();
    renderTrainingBadges();

    if (trainingRecords.length === 0) {
        list.innerHTML = "";
        empty.classList.remove("hidden");
        return;
    }
    empty.classList.add("hidden");

    list.innerHTML = trainingRecords.map(r => {
        const typeLabel = RUN_TYPE_LABELS[r.run_type] || "其他";
        const feelingLabel = r.feeling ? FEELING_LABELS[r.feeling] || "" : "";
        const weatherLabel = r.weather ? WEATHER_LABELS[r.weather] || "" : "";
        const extras = [];
        if (r.avg_hr) extras.push(`心率 ${r.avg_hr}`);
        if (r.rpe) extras.push(`RPE ${r.rpe}`);
        if (feelingLabel) extras.push(feelingLabel);
        if (weatherLabel) extras.push(weatherLabel);
        if (r.location) extras.push(r.location);

        return `
            <div class="record-card run-type-${r.run_type}" data-id="${r.id}">
                <div class="record-card-header">
                    <span class="record-type-badge type-${r.run_type}">${typeLabel}</span>
                    <span class="record-date">${formatDateLabel(r.date)}</span>
                </div>
                <div class="record-card-stats">
                    <span class="record-stat">${r.distance_km}<span class="record-stat-label">km</span></span>
                    <span class="record-stat">${formatDuration(r.duration_min, r.duration_sec)}<span class="record-stat-label">时长</span></span>
                    <span class="record-stat">${formatPace(r.pace_sec_per_km)}<span class="record-stat-label">/km</span></span>
                </div>
                ${r.notes ? `<div class="record-card-notes">${escapeHtml(r.notes)}</div>` : ""}
                ${extras.length > 0 ? `<div class="record-card-extra">${extras.join(" · ")}</div>` : ""}
            </div>
        `;
    }).join("");

    list.querySelectorAll(".record-card").forEach(card => {
        card.addEventListener("click", () => openRecordEditor(card.dataset.id));
    });
}

/* ----- 附加功能: 每日金句 / 个人记录 / 成就徽章 ----- */

const RUN_QUOTES = [
    "每一步都算数。",
    "跑得慢没关系，跑了就赢了没跑的。",
    "今天跑的每一步，都是未来感谢自己的理由。",
    "不在于你跑多快，而在于你不停下。",
    "跑步是与自己的对话，不是与别人的竞赛。",
    "汗水是脂肪的眼泪。",
    "坚持不是因为有希望才坚持，是坚持了才有希望。",
    "今天的疲惫，是明天的 strength。",
    "跑者不是因为强大才跑，是因为跑了才强大。",
    "每一次出门跑步，都是对懒惰的胜利。",
];

function renderTrainingQuote() {
    const el = $("trainingQuote");
    if (!el) return;
    const quote = RUN_QUOTES[Math.floor(Math.random() * RUN_QUOTES.length)];
    el.innerHTML = `<span class="quote-icon">💬</span>${quote}`;
}

function renderTrainingPR() {
    const el = $("trainingPR");
    if (!el) return;
    const records = trainingRecords;
    if (records.length === 0) {
        el.innerHTML = `<div class="pr-card"><div class="pr-card-icon">🏆</div><div class="pr-card-info"><div class="pr-card-value">—</div><div class="pr-card-label">开始记录后显示</div></div></div>`;
        return;
    }

    // 最快配速
    const validPaces = records.filter(r => r.pace_sec_per_km > 0);
    const fastestPace = validPaces.length > 0
        ? Math.min(...validPaces.map(r => r.pace_sec_per_km))
        : 0;

    // 最长距离
    const longestRun = Math.max(...records.map(r => r.distance_km || 0));

    // 累计公里
    const totalDist = records.reduce((s, r) => s + (r.distance_km || 0), 0);

    // 累计时长
    const totalSec = records.reduce((s, r) => s + (r.duration_min || 0) * 60 + (r.duration_sec || 0), 0);
    const totalHours = (totalSec / 3600).toFixed(1);

    el.innerHTML = `
        <div class="pr-card">
            <div class="pr-card-icon">⚡</div>
            <div class="pr-card-info">
                <div class="pr-card-value">${fastestPace > 0 ? formatPace(fastestPace) : "—"}</div>
                <div class="pr-card-label">最快配速 /km</div>
            </div>
        </div>
        <div class="pr-card">
            <div class="pr-card-icon">📏</div>
            <div class="pr-card-info">
                <div class="pr-card-value">${longestRun.toFixed(1)} km</div>
                <div class="pr-card-label">单次最长</div>
            </div>
        </div>
        <div class="pr-card">
            <div class="pr-card-icon">📊</div>
            <div class="pr-card-info">
                <div class="pr-card-value">${totalDist.toFixed(1)} km</div>
                <div class="pr-card-label">累计公里</div>
            </div>
        </div>
        <div class="pr-card">
            <div class="pr-card-icon">⏱️</div>
            <div class="pr-card-info">
                <div class="pr-card-value">${totalHours} h</div>
                <div class="pr-card-label">累计时长</div>
            </div>
        </div>
    `;
}

function renderTrainingBadges() {
    const el = $("trainingBadges");
    if (!el) return;
    const records = trainingRecords;

    // 计算各项成就
    const totalRuns = records.length;
    const totalDist = records.reduce((s, r) => s + (r.distance_km || 0), 0);
    const has5KUnder30 = records.some(r => {
        if (r.distance_km < 4.8) return false;
        const totalSec = (r.duration_min || 0) * 60 + (r.duration_sec || 0);
        return totalSec > 0 && totalSec <= 1800;
    });
    const hasLongRun10 = records.some(r => r.distance_km >= 10);
    const hasInterval = records.some(r => r.run_type === "interval");
    const hasTempo = records.some(r => r.run_type === "tempo");

    const badges = [
        { icon: "🎯", name: "首次跑步", unlocked: totalRuns >= 1 },
        { icon: "🏃", name: "10次训练", unlocked: totalRuns >= 10 },
        { icon: "💯", name: "累计100km", unlocked: totalDist >= 100 },
        { icon: "⚡", name: "5K进30分", unlocked: has5KUnder30 },
        { icon: "🌙", name: "长距离10km+", unlocked: hasLongRun10 },
        { icon: "🔥", name: "间歇达人", unlocked: hasInterval },
        { icon: "💨", name: "节奏跑者", unlocked: hasTempo },
        { icon: "🏆", name: "50次训练", unlocked: totalRuns >= 50 },
    ];

    el.innerHTML = badges.map(b => `
        <div class="badge ${b.unlocked ? "unlocked" : ""}">
            <div class="badge-check">✓</div>
            <div class="badge-icon">${b.icon}</div>
            <div class="badge-name">${b.name}</div>
        </div>
    `).join("");
}

function updatePacePreview() {
    const dist = parseFloat($("recordDistance").value) || 0;
    const min = parseInt($("recordDurationMin").value) || 0;
    const sec = parseInt($("recordDurationSec").value) || 0;
    const totalSec = min * 60 + sec;
    if (dist > 0 && totalSec > 0) {
        const pace = Math.round(totalSec / dist);
        $("pacePreview").textContent = `配速: ${formatPace(pace)} /km`;
    } else {
        $("pacePreview").textContent = "配速: 填入距离和时长后自动计算";
    }
}

let shoeOptionsCache = [];

async function populateShoeSelect() {
    const select = $("recordShoe");
    if (!select) return;
    // 保留当前选中值
    const current = select.value;
    if (shoeOptionsCache.length === 0) {
        try {
            const res = await fetch("/api/shoes");
            shoeOptionsCache = await res.json();
        } catch (err) {
            shoeOptionsCache = [];
        }
    }
    select.innerHTML = '<option value="">不选</option>' + shoeOptionsCache
        .filter(s => !s.retired)
        .map(s => {
            const name = `${escapeHtml(s.brand || "")} ${escapeHtml(s.model || "")}`.trim() || "未命名跑鞋";
            return `<option value="${escapeHtml(s.id)}">${name} (${s.current_mileage_km || 0}km)</option>`;
        }).join("");
    select.value = current;
}

function openRecordEditor(id) {
    editingRecordId = id;
    const modal = $("recordModal");
    const title = $("recordModalTitle");
    const deleteBtn = $("recordDelete");

    if (id) {
        const record = trainingRecords.find(r => r.id === id);
        if (!record) return;
        title.textContent = "编辑训练记录";
        $("recordDate").value = record.date || "";
        $("recordType").value = record.run_type || "easy";
        $("recordDistance").value = record.distance_km || "";
        $("recordDurationMin").value = record.duration_min || "";
        $("recordDurationSec").value = record.duration_sec || "";
        $("recordHr").value = record.avg_hr || "";
        $("recordRpe").value = record.rpe || "";
        $("recordFeeling").value = record.feeling || "";
        $("recordWeather").value = record.weather || "";
        $("recordLocation").value = record.location || "";
        $("recordNotes").value = record.notes || "";
        populateShoeSelect();
        $("recordShoe").value = record.shoe_id || "";
        deleteBtn.classList.remove("hidden");
    } else {
        title.textContent = "添加训练记录";
        $("recordDate").value = todayString();
        $("recordType").value = "easy";
        $("recordDistance").value = "";
        $("recordDurationMin").value = "";
        $("recordDurationSec").value = "";
        $("recordHr").value = "";
        $("recordRpe").value = "";
        $("recordFeeling").value = "";
        $("recordWeather").value = "";
        $("recordLocation").value = "";
        $("recordNotes").value = "";
        populateShoeSelect();
        $("recordShoe").value = "";
        deleteBtn.classList.add("hidden");
    }
    updatePacePreview();
    openModal("recordModal");
    setTimeout(() => $("recordDistance").focus(), 250);
}

async function saveCurrentRecord() {
    const date = $("recordDate").value || todayString();
    const distance = parseFloat($("recordDistance").value) || 0;
    const min = parseInt($("recordDurationMin").value) || 0;
    const sec = parseInt($("recordDurationSec").value) || 0;

    if (distance <= 0) {
        showToast("请输入跑步距离");
        return;
    }
    if (min <= 0 && sec <= 0) {
        showToast("请输入跑步时长");
        return;
    }

    const body = {
        date,
        distance_km: distance,
        duration_min: min,
        duration_sec: sec,
        run_type: $("recordType").value,
        avg_hr: $("recordHr").value ? parseInt($("recordHr").value) : null,
        rpe: $("recordRpe").value ? parseInt($("recordRpe").value) : null,
        feeling: $("recordFeeling").value,
        weather: $("recordWeather").value,
        location: $("recordLocation").value,
        notes: $("recordNotes").value,
        shoe_id: $("recordShoe").value || null,
    };

    try {
        let res;
        if (editingRecordId) {
            res = await fetch(`/api/training-records/${editingRecordId}`, {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(body),
            });
        } else {
            res = await fetch("/api/training-records", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(body),
            });
        }
        if (!res.ok) throw new Error("保存失败");
        closeModal("recordModal");
        loadTrainingRecords();
        loadTrainingStats();
        loadTrainingChart();
        showToast(editingRecordId ? "已更新" : "已添加训练记录");
    } catch (err) {
        showToast("保存失败: " + err.message);
    }
}

async function deleteCurrentRecord() {
    if (!editingRecordId) return;
    if (!confirm("确定删除这条训练记录？")) return;
    try {
        const res = await fetch(`/api/training-records/${editingRecordId}`, {
            method: "DELETE",
        });
        if (!res.ok) throw new Error("删除失败");
        closeModal("recordModal");
        loadTrainingRecords();
        loadTrainingStats();
        loadTrainingChart();
        showToast("已删除");
    } catch (err) {
        showToast("删除失败: " + err.message);
    }
}

/* ===== Strength Training ===== */
let strengthRecords = [];
let editingStrengthId = null;

const STRENGTH_CATEGORY_COLORS = {
    "胸": "#8A8A8A", "背": "#9A9A9A", "腿": "#7A7A7A",
    "核心": "#BDBDBD", "肩": "#A0A0A0", "臂": "#A8A8A8",
};

async function loadStrengthRecords() {
    try {
        const res = await fetch("/api/strength-records?filter=all");
        if (!res.ok) throw new Error("加载失败");
        strengthRecords = await res.json();
        renderStrengthRecords();
    } catch (err) {
        console.error("loadStrengthRecords:", err);
    }
}

async function loadStrengthStats() {
    try {
        const res = await fetch("/api/strength-records/stats?period=week");
        if (!res.ok) throw new Error("加载失败");
        const stats = await res.json();
        renderStrengthStats(stats);
    } catch (err) {
        console.error("loadStrengthStats:", err);
    }
}

function renderStrengthStats(stats) {
    const el = $("strengthStats");
    if (!el) return;
    const cats = stats.by_category || {};
    const catText = Object.entries(cats).map(([k, v]) => `${k}${v}次`).join(" · ") || "无";
    el.innerHTML = `
        <div class="stat-card">
            <div class="stat-card-icon">💪</div>
            <div class="stat-card-value">${stats.total_sessions}</div>
            <div class="stat-card-label">本周训练</div>
        </div>
        <div class="stat-card">
            <div class="stat-card-icon">🏋️</div>
            <div class="stat-card-value">${stats.total_volume_kg}</div>
            <div class="stat-card-label">总训练量(kg)</div>
        </div>
        <div class="stat-card">
            <div class="stat-card-icon">📊</div>
            <div class="stat-card-value">${stats.avg_volume_per_session}</div>
            <div class="stat-card-label">场均训练量</div>
        </div>
        <div class="stat-card">
            <div class="stat-card-icon">🎯</div>
            <div class="stat-card-value" style="font-size:14px">${escapeHtml(catText)}</div>
            <div class="stat-card-label">部位分布</div>
        </div>
    `;
}

function renderStrengthRecords() {
    const list = $("strengthList");
    const empty = $("strengthEmpty");
    if (!list || !empty) return;

    if (strengthRecords.length === 0) {
        list.innerHTML = "";
        empty.classList.remove("hidden");
        return;
    }
    empty.classList.add("hidden");

    list.innerHTML = strengthRecords.map(r => {
        const color = STRENGTH_CATEGORY_COLORS[r.category] || "#1A1A1A";
        return `
            <div class="record-card strength-card" data-id="${escapeHtml(r.id)}">
                <div class="record-card-header">
                    <span class="record-type-badge" style="background:${color}">${escapeHtml(r.category)}</span>
                    <span class="record-date">${formatDateLabel(r.date)}</span>
                </div>
                <div class="record-card-stats">
                    <span class="record-stat">${escapeHtml(r.exercise_name || "未命名")}<span class="record-stat-label">动作</span></span>
                    <span class="record-stat">${r.sets}×${r.reps}<span class="record-stat-label">组×次</span></span>
                    <span class="record-stat">${r.weight_kg}<span class="record-stat-label">kg</span></span>
                    <span class="record-stat">${r.total_volume}<span class="record-stat-label">总量kg</span></span>
                </div>
                ${r.notes ? `<div class="record-card-notes">${escapeHtml(r.notes)}</div>` : ""}
            </div>
        `;
    }).join("");

    list.querySelectorAll(".strength-card").forEach(card => {
        card.addEventListener("click", () => openStrengthEditor(card.dataset.id));
    });
}

function updateVolumePreview() {
    const sets = parseInt($("strengthSets").value) || 0;
    const reps = parseInt($("strengthReps").value) || 0;
    const weight = parseFloat($("strengthWeight").value) || 0;
    if (sets > 0 && reps > 0 && weight > 0) {
        const vol = (sets * reps * weight).toFixed(1);
        $("volumePreview").textContent = `训练量: ${vol} kg (${sets}×${reps}×${weight})`;
    } else {
        $("volumePreview").textContent = "训练量: 填入后自动计算";
    }
}

function openStrengthEditor(id) {
    editingStrengthId = id;
    const title = $("strengthModalTitle");
    const deleteBtn = $("strengthDelete");

    if (id) {
        const record = strengthRecords.find(r => r.id === id);
        if (!record) return;
        title.textContent = "编辑力量训练";
        $("strengthDate").value = record.date || "";
        $("strengthCategory").value = record.category || "核心";
        $("strengthExercise").value = record.exercise_name || "";
        $("strengthSets").value = record.sets || "";
        $("strengthReps").value = record.reps || "";
        $("strengthWeight").value = record.weight_kg || "";
        $("strengthNotes").value = record.notes || "";
        deleteBtn.classList.remove("hidden");
    } else {
        title.textContent = "添加力量训练";
        $("strengthDate").value = todayString();
        $("strengthCategory").value = "核心";
        $("strengthExercise").value = "";
        $("strengthSets").value = "";
        $("strengthReps").value = "";
        $("strengthWeight").value = "";
        $("strengthNotes").value = "";
        deleteBtn.classList.add("hidden");
    }
    updateVolumePreview();
    openModal("strengthModal");
    setTimeout(() => $("strengthExercise").focus(), 250);
}

async function saveCurrentStrength() {
    const date = $("strengthDate").value || todayString();
    const category = $("strengthCategory").value;
    const exercise_name = $("strengthExercise").value.trim();
    const sets = parseInt($("strengthSets").value) || 0;
    const reps = parseInt($("strengthReps").value) || 0;
    const weight_kg = parseFloat($("strengthWeight").value) || 0;
    const notes = $("strengthNotes").value.trim();

    if (!exercise_name && !notes) {
        closeModal("strengthModal");
        return;
    }

    const body = { date, category, exercise_name, sets, reps, weight_kg, notes };

    try {
        let res;
        if (editingStrengthId) {
            res = await fetch(`/api/strength-records/${encodeURIComponent(editingStrengthId)}`, {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(body),
            });
        } else {
            res = await fetch("/api/strength-records", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(body),
            });
        }
        if (!res.ok) throw new Error("保存失败");
        closeModal("strengthModal");
        loadStrengthRecords();
        loadStrengthStats();
        showToast(editingStrengthId ? "已更新" : "已添加力量训练记录");
    } catch (err) {
        showToast("保存失败: " + err.message);
    }
}

async function deleteCurrentStrength() {
    if (!editingStrengthId) return;
    if (!confirm("确定删除这条力量训练记录？")) return;
    try {
        const res = await fetch(`/api/strength-records/${encodeURIComponent(editingStrengthId)}`, {
            method: "DELETE",
        });
        if (!res.ok) throw new Error("删除失败");
        closeModal("strengthModal");
        loadStrengthRecords();
        loadStrengthStats();
        showToast("已删除");
    } catch (err) {
        showToast("删除失败: " + err.message);
    }
}

/* ===== Warm-up & Stretching Guide ===== */
const WARMUP_EXERCISES = [
    { name: "高抬腿走", duration: "30秒", emoji: "🦵", desc: "原地高抬腿，膝盖提到腰部高度，手臂自然摆动。激活髋屈肌和核心。", tips: "保持上身直立，不要弯腰" },
    { name: "后踢腿跑", duration: "30秒", emoji: "🏃", desc: "原地跑动，脚跟踢向臀部，激活股四头肌和腘绳肌。", tips: "保持核心收紧，轻快速率" },
    { name: "侧向弓步", duration: "每侧8次", emoji: "🤸", desc: "向侧方迈步下蹲，激活臀中肌和内收肌群。", tips: "膝盖不超过脚尖，重心在支撑腿" },
    { name: "腿部摆动", duration: "每腿15次", emoji: "🌀", desc: "前后摆动腿部，活动髋关节，增加活动度。", tips: "幅度逐渐加大，不要猛烈发力" },
    { name: "踝关节绕环", duration: "每脚10次", emoji: "🦶", desc: "提踵站立，踝关节顺时针/逆时针绕环，激活踝关节稳定肌群。", tips: "动作缓慢有控制，全幅度" },
];

const STRETCH_EXERCISES = [
    { name: "股四头肌拉伸", duration: "每侧30秒", emoji: "🦵", desc: "单腿站立，手抓脚踝拉向臀部，拉伸大腿前侧。", tips: "膝盖指向地面，不外翻" },
    { name: "腘绳肌拉伸", duration: "每侧30秒", emoji: "🧎", desc: "坐姿，一腿伸直，上身前倾够脚尖，拉伸大腿后侧。", tips: "感受大腿后侧牵拉，不要弓背" },
    { name: "小腿拉伸", duration: "每侧30秒", emoji: "🦶", desc: "弓步推墙，后腿伸直脚跟着地，拉伸小腿和跟腱。", tips: "后脚脚尖朝前，脚跟不离开地面" },
    { name: "臀肌拉伸", duration: "每侧30秒", emoji: "🍑", desc: "仰卧，一腿交叉放在另一腿膝上，双手拉大腿靠向胸口。", tips: "感受臀部外侧牵拉" },
    { name: "髂胫束拉伸", duration: "每侧30秒", emoji: "🤸", desc: "站立交叉腿，侧弯上身，拉伸大腿外侧。", tips: "感受侧腰和大腿外侧牵拉" },
    { name: "足底拉伸", duration: "每侧30秒", emoji: "🦶", desc: "坐姿，一脚放在另一膝上，手拉脚趾向上，拉伸足底筋膜。", tips: "缓慢拉伸，感受足底牵拉感" },
];

function renderWarmupList() {
    const el = $("warmupList");
    if (!el) return;
    el.innerHTML = WARMUP_EXERCISES.map((ex, i) => `
        <div class="warmup-card">
            <div class="warmup-card-header">
                <span class="warmup-emoji">${ex.emoji}</span>
                <div class="warmup-card-info">
                    <div class="warmup-card-name">${i + 1}. ${escapeHtml(ex.name)}</div>
                    <div class="warmup-card-duration">${escapeHtml(ex.duration)}</div>
                </div>
            </div>
            <div class="warmup-card-desc">${escapeHtml(ex.desc)}</div>
            <div class="warmup-card-tips">💡 ${escapeHtml(ex.tips)}</div>
        </div>
    `).join("");
}

function renderStretchList() {
    const el = $("stretchList");
    if (!el) return;
    el.innerHTML = STRETCH_EXERCISES.map((ex, i) => `
        <div class="warmup-card">
            <div class="warmup-card-header">
                <span class="warmup-emoji">${ex.emoji}</span>
                <div class="warmup-card-info">
                    <div class="warmup-card-name">${i + 1}. ${escapeHtml(ex.name)}</div>
                    <div class="warmup-card-duration">${escapeHtml(ex.duration)}</div>
                </div>
            </div>
            <div class="warmup-card-desc">${escapeHtml(ex.desc)}</div>
            <div class="warmup-card-tips">💡 ${escapeHtml(ex.tips)}</div>
        </div>
    `).join("");
}

/* ===== Body Metrics ===== */
let bodyMetrics = [];
let editingMetricId = null;

function loadBodyMetrics() {
    fetch("/api/body-metrics?filter=recent30")
        .then(r => r.json())
        .then(data => {
            bodyMetrics = data;
            renderBodyList();
        })
        .catch(err => console.error("加载身体指标失败", err));
}

function loadBodyStats() {
    fetch("/api/body-metrics/stats?period=week")
        .then(r => r.json())
        .then(stats => {
            renderBodyRecovery(stats);
            renderBodyWarning(stats);
            renderBodyStatsCards(stats);
        })
        .catch(err => console.error("加载身体统计失败", err));
    loadBodyTrend("weight_kg", "bodyWeightChart");
    loadBodyTrend("resting_hr", "bodyHrChart");
}

function loadBodyTrend(metric, svgId) {
    fetch(`/api/body-metrics/trend?metric=${metric}&days=30`)
        .then(r => r.json())
        .then(data => renderTrendChart(svgId, data, metric))
        .catch(err => console.error("加载趋势失败", err));
}

function renderTrendChart(svgId, data, metric) {
    const svg = $(svgId);
    if (!svg) return;
    if (!data || data.length === 0) {
        svg.innerHTML = `<text x="160" y="70" text-anchor="middle" fill="#a0aec0" font-size="12">暂无数据</text>`;
        return;
    }
    const w = 320, h = 140, pad = 20;
    const values = data.map(d => d.value);
    const minV = Math.min(...values), maxV = Math.max(...values);
    const range = (maxV - minV) || 1;
    const stepX = (w - pad * 2) / Math.max(data.length - 1, 1);

    const points = data.map((d, i) => {
        const x = pad + i * stepX;
        const y = pad + (h - pad * 2) * (1 - (d.value - minV) / range);
        return [x, y];
    });

    const pathD = points.map((p, i) => (i === 0 ? "M" : "L") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
    const areaD = pathD + ` L${points[points.length - 1][0].toFixed(1)} ${h - pad} L${points[0][0].toFixed(1)} ${h - pad} Z`;

    const circles = points.map(p => `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="2.5" fill="#1A1A1A"/>`).join("");
    const last = points[points.length - 1];
    const lastLabel = `<text x="${last[0].toFixed(1)}" y="${(last[1] - 8).toFixed(1)}" text-anchor="end" fill="#2d3748" font-size="10">${values[values.length - 1]}</text>`;

    svg.innerHTML = `
        <defs>
            <linearGradient id="trendGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#1A1A1A" stop-opacity="0.3"/>
                <stop offset="100%" stop-color="#1A1A1A" stop-opacity="0"/>
            </linearGradient>
        </defs>
        <path d="${areaD}" fill="url(#trendGrad)"/>
        <path d="${pathD}" fill="none" stroke="#1A1A1A" stroke-width="2" stroke-linejoin="round"/>
        ${circles}
        ${lastLabel}
    `;
}

function renderBodyRecovery(stats) {
    const el = $("bodyRecovery");
    if (!el) return;
    const recovery = stats.recovery || {};
    if (!recovery.score) {
        el.innerHTML = "";
        return;
    }
    const color = recovery.score >= 80 ? "#3A3A3A" : recovery.score >= 60 ? "#6A6A6A" : recovery.score >= 40 ? "#9A9A9A" : "#BCBCBC";
    el.innerHTML = `
        <div class="recovery-card" style="border-left:3px solid ${color}">
            <div class="recovery-score">${recovery.score}<span>/100</span></div>
            <div class="recovery-label">恢复状态: ${recovery.level}</div>
        </div>
    `;
}

function renderBodyWarning(stats) {
    const el = $("bodyWarning");
    if (!el) return;
    const over = stats.overtraining || {};
    if (over.warning) {
        el.innerHTML = `<div class="warning-banner">⚠️ ${escapeHtml(over.message)}</div>`;
    } else {
        el.innerHTML = "";
    }
}

function renderBodyStatsCards(stats) {
    const el = $("bodyStats");
    if (!el) return;
    const cards = [
        { label: "平均体重", value: stats.avg_weight ? stats.avg_weight + "kg" : "—" },
        { label: "平均静息心率", value: stats.avg_resting_hr ? stats.avg_resting_hr + "bpm" : "—" },
        { label: "平均睡眠", value: stats.avg_sleep_hours ? stats.avg_sleep_hours + "h" : "—" },
        { label: "平均睡眠质量", value: stats.avg_sleep_quality ? stats.avg_sleep_quality + "/5" : "—" },
    ];
    el.innerHTML = cards.map(c => `
        <div class="body-stat-card">
            <div class="body-stat-value">${c.value}</div>
            <div class="body-stat-label">${c.label}</div>
        </div>
    `).join("");
}

function renderBodyList() {
    const list = $("bodyList");
    if (!list) return;
    if (bodyMetrics.length === 0) {
        list.innerHTML = `<div class="body-empty">还没有身体指标记录</div>`;
        return;
    }
    list.innerHTML = bodyMetrics.slice(0, 20).map(m => `
        <div class="body-card" data-id="${escapeHtml(m.id)}">
            <div class="body-card-date">${formatDateLabel(m.date)}</div>
            <div class="body-card-stats">
                ${m.weight_kg ? `<span class="body-chip">⚖️ ${m.weight_kg}kg</span>` : ""}
                ${m.resting_hr ? `<span class="body-chip">❤️ ${m.resting_hr}bpm</span>` : ""}
                ${m.sleep_hours ? `<span class="body-chip">😴 ${m.sleep_hours}h</span>` : ""}
                ${m.mood ? `<span class="body-chip">${escapeHtml(m.mood)}</span>` : ""}
            </div>
            ${m.notes ? `<div class="body-card-notes">${escapeHtml(m.notes)}</div>` : ""}
        </div>
    `).join("");
    list.querySelectorAll(".body-card").forEach(card => {
        card.addEventListener("click", () => openMetricEditor(card.dataset.id));
    });
}

function openMetricEditor(id) {
    editingMetricId = id;
    const title = $("metricModalTitle");
    const deleteBtn = $("metricDelete");
    if (id) {
        const m = bodyMetrics.find(x => x.id === id);
        if (!m) return;
        title.textContent = "编辑身体指标";
        deleteBtn.classList.remove("hidden");
        $("metricDate").value = m.date || "";
        $("metricWeight").value = m.weight_kg || "";
        $("metricRestingHr").value = m.resting_hr || "";
        $("metricSleepHours").value = m.sleep_hours || "";
        $("metricSleepQuality").value = m.sleep_quality || "";
        $("metricMood").value = m.mood || "";
        $("metricNotes").value = m.notes || "";
    } else {
        title.textContent = "记录身体指标";
        deleteBtn.classList.add("hidden");
        $("metricDate").value = todayString();
        $("metricWeight").value = "";
        $("metricRestingHr").value = "";
        $("metricSleepHours").value = "";
        $("metricSleepQuality").value = "";
        $("metricMood").value = "";
        $("metricNotes").value = "";
    }
    openModal("metricModal");
    setTimeout(() => $("metricWeight").focus(), 250);
}

async function saveCurrentMetric() {
    const date = $("metricDate").value || todayString();
    const weight_kg = parseFloat($("metricWeight").value) || 0;
    const resting_hr = parseInt($("metricRestingHr").value) || 0;
    const sleep_hours = parseFloat($("metricSleepHours").value) || 0;
    const sleep_quality = parseInt($("metricSleepQuality").value) || 0;
    const mood = $("metricMood").value;
    const notes = $("metricNotes").value.trim();

    try {
        let res;
        if (editingMetricId) {
            res = await fetch(`/api/body-metrics/${encodeURIComponent(editingMetricId)}`, {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ date, weight_kg, resting_hr, sleep_hours, sleep_quality, mood, notes }),
            });
        } else {
            res = await fetch("/api/body-metrics", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ date, weight_kg, resting_hr, sleep_hours, sleep_quality, mood, notes }),
            });
        }
        if (!res.ok) throw new Error("保存失败");
        closeModal("metricModal");
        loadBodyMetrics();
        loadBodyStats();
        showToast("已保存");
    } catch (err) {
        showToast("保存失败: " + err.message);
    }
}

async function deleteCurrentMetric() {
    if (!editingMetricId) return;
    if (!confirm("确定删除这条记录?")) return;
    try {
        const res = await fetch(`/api/body-metrics/${encodeURIComponent(editingMetricId)}`, { method: "DELETE" });
        if (!res.ok) throw new Error("删除失败");
        closeModal("metricModal");
        loadBodyMetrics();
        loadBodyStats();
        showToast("已删除");
    } catch (err) {
        showToast("删除失败: " + err.message);
    }
}

/* ===== Shoe Management ===== */
let shoes = [];
let editingShoeId = null;

function loadShoes() {
    fetch("/api/shoes")
        .then(r => r.json())
        .then(data => {
            shoes = data;
            renderShoes();
        })
        .catch(err => console.error("加载跑鞋失败", err));
}

function renderShoes() {
    const list = $("shoeList");
    if (!list) return;
    if (shoes.length === 0) {
        list.innerHTML = `<div class="shoe-empty">还没有跑鞋记录，点击右上角添加</div>`;
        return;
    }
    const TYPE_LABELS = { daily: "日常训练", race: "竞速比赛", trail: "越野", recovery: "恢复慢跑" };
    list.innerHTML = shoes.map(s => {
        const mileage = s.current_mileage_km || 0;
        const pct = Math.min((mileage / 800) * 100, 100);
        const color = pct >= 80 ? "#4A4A4A" : pct >= 60 ? "#8A8A8A" : "#BCBCBC";
        const retired = s.retired;
        return `
        <div class="shoe-card ${retired ? "retired" : ""}" data-id="${escapeHtml(s.id)}">
            <div class="shoe-card-header">
                <div class="shoe-name">${escapeHtml(s.brand || "")} ${escapeHtml(s.model || "")}</div>
                <div class="shoe-type">${TYPE_LABELS[s.shoe_type] || s.shoe_type}</div>
            </div>
            ${s.color ? `<div class="shoe-color">颜色: ${escapeHtml(s.color)}</div>` : ""}
            ${s.purchase_date ? `<div class="shoe-date">购买: ${formatDateLabel(s.purchase_date)}</div>` : ""}
            <div class="shoe-mileage-bar">
                <div class="shoe-mileage-fill" style="width:${pct}%;background:${color}"></div>
            </div>
            <div class="shoe-mileage-text">${mileage.toFixed(1)} / 800 km</div>
            ${pct >= 80 && !retired ? `<div class="shoe-warning">⚠️ 建议更换跑鞋</div>` : ""}
            ${retired ? `<div class="shoe-retired-badge">已退役</div>` : ""}
        </div>
        `;
    }).join("");
    list.querySelectorAll(".shoe-card").forEach(card => {
        card.addEventListener("click", () => openShoeEditor(card.dataset.id));
    });
}

function openShoeEditor(id) {
    editingShoeId = id;
    const title = $("shoeModalTitle");
    const deleteBtn = $("shoeDelete");
    if (id) {
        const s = shoes.find(x => x.id === id);
        if (!s) return;
        title.textContent = "编辑跑鞋";
        deleteBtn.classList.remove("hidden");
        $("shoeBrand").value = s.brand || "";
        $("shoeModel").value = s.model || "";
        $("shoeColor").value = s.color || "";
        $("shoePurchaseDate").value = s.purchase_date || "";
        $("shoeType").value = s.shoe_type || "daily";
        $("shoeMileage").value = s.current_mileage_km || 0;
    } else {
        title.textContent = "添加跑鞋";
        deleteBtn.classList.add("hidden");
        $("shoeBrand").value = "";
        $("shoeModel").value = "";
        $("shoeColor").value = "";
        $("shoePurchaseDate").value = todayString();
        $("shoeType").value = "daily";
        $("shoeMileage").value = "";
    }
    openModal("shoeModal");
    setTimeout(() => $("shoeBrand").focus(), 250);
}

async function saveCurrentShoe() {
    const brand = $("shoeBrand").value.trim();
    const model = $("shoeModel").value.trim();
    const color = $("shoeColor").value.trim();
    const purchase_date = $("shoePurchaseDate").value;
    const shoe_type = $("shoeType").value;
    const current_mileage_km = parseFloat($("shoeMileage").value) || 0;

    if (!brand && !model) {
        showToast("请填写品牌或型号");
        return;
    }

    try {
        let res;
        if (editingShoeId) {
            res = await fetch(`/api/shoes/${encodeURIComponent(editingShoeId)}`, {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ brand, model, color, purchase_date, shoe_type, current_mileage_km }),
            });
        } else {
            res = await fetch("/api/shoes", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ brand, model, color, purchase_date, shoe_type, current_mileage_km }),
            });
        }
        if (!res.ok) throw new Error("保存失败");
        closeModal("shoeModal");
        loadShoes();
        showToast("已保存");
    } catch (err) {
        showToast("保存失败: " + err.message);
    }
}

async function deleteCurrentShoe() {
    if (!editingShoeId) return;
    if (!confirm("确定删除这双跑鞋?")) return;
    try {
        const res = await fetch(`/api/shoes/${encodeURIComponent(editingShoeId)}`, { method: "DELETE" });
        if (!res.ok) throw new Error("删除失败");
        closeModal("shoeModal");
        loadShoes();
        showToast("已删除");
    } catch (err) {
        showToast("删除失败: " + err.message);
    }
}

document.addEventListener("DOMContentLoaded", init);
