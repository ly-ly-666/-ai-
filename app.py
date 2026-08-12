"""跑步AI教练 - FastAPI 后端入口."""

import os
import socket
import json
import time
from datetime import datetime, timedelta
from dataclasses import asdict

from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from typing import List, Optional
from pydantic import BaseModel, Field

from knowledge.loader import load_books
from knowledge.searcher import KnowledgeSearcher
from knowledge.answerer import Answerer
from knowledge.profile import ProfileManager
from knowledge.notes_manager import NotesManager
from knowledge.training_manager import TrainingManager
from knowledge.strength_manager import StrengthManager
from knowledge.body_metrics_manager import BodyMetricsManager
from knowledge.shoe_manager import ShoeManager
from knowledge.topics import TOPICS
from knowledge.llm_client import (
    LLMClient,
    load_config as load_llm_config,
    save_config as save_llm_config,
    delete_config as delete_llm_config,
    mask_key,
    PRESETS,
)


BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = FastAPI(title="跑步AI教练", version="2.1.0")


@app.middleware("http")
async def no_cache_middleware(request: Request, call_next):
    """防止浏览器缓存 HTML/JS/CSS, 确保每次加载最新版本."""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.endswith((".html", ".js", ".css")):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response

# 全局组件
searcher = KnowledgeSearcher()
answerer = None
profile_manager = ProfileManager(
    os.path.join(BASE_DIR, "data", "runner_profile.json")
)
notes_manager = NotesManager(
    os.path.join(BASE_DIR, "data", "notes.json")
)
training_manager = TrainingManager(
    os.path.join(BASE_DIR, "data", "training_records.json")
)
strength_manager = StrengthManager(
    os.path.join(BASE_DIR, "data", "strength_records.json")
)
body_metrics_manager = BodyMetricsManager(
    os.path.join(BASE_DIR, "data", "body_metrics.json")
)
shoe_manager = ShoeManager(
    os.path.join(BASE_DIR, "data", "shoes.json")
)


@app.on_event("startup")
def startup():
    global searcher, answerer
    books = load_books(BASE_DIR)
    searcher.load_books(books)

    # 初始化 LLM 客户端 (如果已配置)
    llm_client = LLMClient.from_config()
    if llm_client:
        print(f"LLM 已配置: {llm_client.url} / {llm_client.model}")

    # 初始化答案合成引擎
    bm25_idx, sentences_data = searcher.get_sentence_data()
    answerer = Answerer(
        bm25_sentence_index=bm25_idx,
        sentences_data=sentences_data,
        page_searcher=searcher,
        profile_manager=profile_manager,
        llm_client=llm_client,
        notes_manager=notes_manager,
        training_manager=training_manager,
        strength_manager=strength_manager,
        body_metrics_manager=body_metrics_manager,
        shoe_manager=shoe_manager,
    )

    print(f"知识库加载完成: {len(books)} 本书, {searcher.total_docs} 页, {searcher.total_sentences} 句")


app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")


@app.get("/")
async def root():
    return FileResponse(os.path.join(BASE_DIR, "static", "index.html"))


@app.get("/api/books")
async def list_books():
    return [
        {
            "id": book.id,
            "title": book.title,
            "page_count": book.page_count,
            "file_size": book.file_size,
        }
        for book in searcher.books
    ]


@app.get("/api/search")
async def search(
    q: str = Query(..., description="搜索关键词"),
    book: str = Query(None, description="限定书籍 ID"),
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=50),
):
    return searcher.search(q, book_id=book, page=page, size=size)


@app.get("/api/books/{book_id}/pages")
async def get_page(book_id: str, page: int = Query(..., ge=1)):
    for book in searcher.books:
        if book.id == book_id:
            if page in book.pages:
                return {
                    "book_id": book.id,
                    "book_title": book.title,
                    "page": page,
                    "content": book.pages[page],
                }
            return JSONResponse({"error": "页面不存在"}, status_code=404)
    return JSONResponse({"error": "书籍不存在"}, status_code=404)


# ===== 新增 API =====

class AskRequest(BaseModel):
    question: str
    top_k: int = 30
    final_count: int = 5
    history: List[dict] = Field(default_factory=list)


@app.post("/api/ask")
async def ask(req: AskRequest):
    """增强问答: 规则式答案合成."""
    if not answerer:
        return JSONResponse({"error": "系统初始化中, 请稍后"}, status_code=503)

    result = answerer.answer(
        req.question,
        top_k_sentences=req.top_k,
        final_count=req.final_count,
        history=req.history,
    )
    return result


@app.post("/api/ask/stream")
async def ask_stream(req: AskRequest):
    """流式问答: 通过 SSE 逐块返回回答内容."""
    if not answerer:
        return JSONResponse({"error": "系统初始化中, 请稍后"}, status_code=503)

    def generate():
        for event in answerer.answer_stream(
            req.question,
            top_k_sentences=req.top_k,
            final_count=req.final_count,
            history=req.history,
        ):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.get("/api/profile")
async def get_profile():
    """获取跑者档案."""
    profile = profile_manager.load()
    return asdict(profile)


@app.put("/api/profile")
async def update_profile(data: dict):
    """更新跑者档案."""
    profile = profile_manager.update(data)
    return asdict(profile)


# ===== 记事本 API (服务器端存储, 多设备同步) =====

class NoteRequest(BaseModel):
    title: str = ""
    content: str = ""
    due_date: Optional[str] = None
    priority: str = "normal"


@app.get("/api/notes")
async def list_notes(filter: str = Query("all")):
    """获取所有笔记, 支持 filter: all/today/week/done."""
    return notes_manager.list_all(filter)


@app.post("/api/notes")
async def create_note(req: NoteRequest):
    """创建笔记."""
    return notes_manager.create(req.title, req.content, req.due_date, req.priority)


@app.put("/api/notes/{note_id}")
async def update_note(note_id: str, req: NoteRequest):
    """更新笔记."""
    note = notes_manager.update(
        note_id, req.title, req.content, req.due_date, req.priority
    )
    if not note:
        return JSONResponse({"error": "笔记不存在"}, status_code=404)
    return note


@app.delete("/api/notes/{note_id}")
async def delete_note(note_id: str):
    """删除笔记."""
    if notes_manager.delete(note_id):
        return {"ok": True}
    return JSONResponse({"error": "笔记不存在"}, status_code=404)


@app.put("/api/notes/{note_id}/toggle")
async def toggle_note(note_id: str):
    """切换待办完成状态."""
    note = notes_manager.toggle(note_id)
    if not note:
        return JSONResponse({"error": "笔记不存在"}, status_code=404)
    return note


class BatchDeleteRequest(BaseModel):
    ids: List[str] = Field(default_factory=list)


@app.post("/api/notes/batch-delete")
async def batch_delete_notes(req: BatchDeleteRequest):
    """批量删除笔记."""
    deleted = notes_manager.batch_delete(req.ids)
    return {"ok": True, "deleted": deleted}


class GeneratePlanRequest(BaseModel):
    plan_text: str
    start_date: Optional[str] = None


@app.post("/api/notes/generate-plan")
async def generate_plan(req: GeneratePlanRequest):
    """AI 解析自然语言训练计划, 批量生成每日待办.

    接收 {plan_text, start_date}, 调用 LLM 解析后批量创建待办.
    start_date 默认今天, 每天的 due_date = start_date + (day-1) 天.
    """
    if not answerer or not answerer.llm_client:
        return JSONResponse(
            {"ok": False, "error": "请先在「AI设置」中配置 AI 后使用此功能"},
            status_code=400,
        )

    plan_text = req.plan_text.strip()
    if not plan_text:
        return JSONResponse({"ok": False, "error": "请输入训练计划内容"}, status_code=400)

    start_date = req.start_date or time.strftime("%Y-%m-%d", time.localtime())
    try:
        start_dt = datetime.strptime(start_date, "%Y-%m-%d")
    except ValueError:
        start_dt = datetime.now()
        start_date = start_dt.strftime("%Y-%m-%d")

    parsed = answerer.parse_training_plan(plan_text)
    if not parsed:
        return JSONResponse(
            {"ok": False, "error": "AI 解析失败，请检查计划描述或稍后重试"},
            status_code=500,
        )

    created = []
    for item in parsed:
        day = item["day"]
        due_date = (start_dt + timedelta(days=day - 1)).strftime("%Y-%m-%d")
        note = notes_manager.create(
            title=item["title"],
            content=item["content"],
            due_date=due_date,
            priority=item["priority"],
        )
        created.append(note)

    return {"ok": True, "created": created, "count": len(created)}


# ===== 训练记录 API =====

class TrainingRecordRequest(BaseModel):
    date: str
    distance_km: float = 0
    duration_min: int = 0
    duration_sec: int = 0
    run_type: str = "easy"
    avg_hr: Optional[int] = None
    rpe: Optional[int] = None
    feeling: str = ""
    weather: str = ""
    location: str = ""
    notes: str = ""
    shoe_id: Optional[str] = None


@app.get("/api/training-records")
async def list_training_records(filter: str = Query("all")):
    """获取训练记录列表, filter: all/week/month."""
    return training_manager.list_all(filter)


@app.post("/api/training-records")
async def create_training_record(req: TrainingRecordRequest):
    """创建训练记录, 关联跑鞋时自动累加里程."""
    return training_manager.create(
        req.date, req.distance_km, req.duration_min, req.duration_sec,
        req.run_type, req.avg_hr, req.rpe, req.feeling,
        req.weather, req.location, req.notes,
        shoe_id=req.shoe_id, shoe_manager=shoe_manager,
    )


@app.put("/api/training-records/{record_id}")
async def update_training_record(record_id: str, req: TrainingRecordRequest):
    """更新训练记录, 跑鞋变化时自动调整里程."""
    record = training_manager.update(
        record_id,
        shoe_manager=shoe_manager,
        date=req.date,
        distance_km=req.distance_km,
        duration_min=req.duration_min,
        duration_sec=req.duration_sec,
        run_type=req.run_type,
        avg_hr=req.avg_hr,
        rpe=req.rpe,
        feeling=req.feeling,
        weather=req.weather,
        location=req.location,
        notes=req.notes,
        shoe_id=req.shoe_id,
    )
    if not record:
        return JSONResponse({"error": "记录不存在"}, status_code=404)
    return record


@app.delete("/api/training-records/{record_id}")
async def delete_training_record(record_id: str):
    """删除训练记录."""
    if training_manager.delete(record_id):
        return {"ok": True}
    return JSONResponse({"error": "记录不存在"}, status_code=404)


@app.get("/api/training-records/stats")
async def training_stats(period: str = Query("week")):
    """获取训练统计数据, period: week/month/all."""
    return training_manager.get_stats(period)


@app.get("/api/training-records/chart")
async def training_chart(weeks: int = Query(4, ge=1, le=12)):
    """获取周跑量图表数据."""
    return training_manager.get_weekly_chart(weeks)


# ===== 力量训练 API =====

class StrengthRecordRequest(BaseModel):
    date: str
    category: str = "核心"
    exercise_name: str = ""
    sets: int = 3
    reps: int = 10
    weight_kg: float = 0
    notes: str = ""


@app.get("/api/strength-records")
async def list_strength_records(filter: str = Query("all")):
    """获取力量训练记录列表, filter: all/week/month."""
    return strength_manager.list_all(filter)


@app.post("/api/strength-records")
async def create_strength_record(req: StrengthRecordRequest):
    """创建力量训练记录."""
    return strength_manager.create(
        req.date, req.category, req.exercise_name,
        req.sets, req.reps, req.weight_kg, req.notes,
    )


@app.put("/api/strength-records/{record_id}")
async def update_strength_record(record_id: str, req: StrengthRecordRequest):
    """更新力量训练记录."""
    record = strength_manager.update(
        record_id,
        date=req.date,
        category=req.category,
        exercise_name=req.exercise_name,
        sets=req.sets,
        reps=req.reps,
        weight_kg=req.weight_kg,
        notes=req.notes,
    )
    if not record:
        return JSONResponse({"error": "记录不存在"}, status_code=404)
    return record


@app.delete("/api/strength-records/{record_id}")
async def delete_strength_record(record_id: str):
    """删除力量训练记录."""
    if strength_manager.delete(record_id):
        return {"ok": True}
    return JSONResponse({"error": "记录不存在"}, status_code=404)


@app.get("/api/strength-records/stats")
async def strength_stats(period: str = Query("week")):
    """获取力量训练统计数据, period: week/month/all."""
    return strength_manager.get_stats(period)


# ===== 身体指标追踪 API =====

class BodyMetricsRequest(BaseModel):
    date: str
    weight_kg: float = 0
    resting_hr: int = 0
    sleep_hours: float = 0
    sleep_quality: int = 0  # 1-5
    mood: str = ""
    notes: str = ""


@app.get("/api/body-metrics")
async def list_body_metrics(filter: str = Query("all")):
    """获取身体指标记录列表, filter: all/week/month/recent30."""
    return body_metrics_manager.list_all(filter)


@app.post("/api/body-metrics")
async def create_body_metrics(req: BodyMetricsRequest):
    """创建或更新当日身体指标 (同日覆盖)."""
    record = body_metrics_manager.create(
        date=req.date,
        weight_kg=req.weight_kg,
        resting_hr=req.resting_hr,
        sleep_hours=req.sleep_hours,
        sleep_quality=req.sleep_quality,
        mood=req.mood,
        notes=req.notes,
    )
    return record


@app.put("/api/body-metrics/{record_id}")
async def update_body_metrics(record_id: str, req: BodyMetricsRequest):
    """更新身体指标记录."""
    record = body_metrics_manager.update(
        record_id,
        weight_kg=req.weight_kg,
        resting_hr=req.resting_hr,
        sleep_hours=req.sleep_hours,
        sleep_quality=req.sleep_quality,
        mood=req.mood,
        notes=req.notes,
    )
    if record is None:
        return JSONResponse({"error": "记录不存在"}, status_code=404)
    return record


@app.delete("/api/body-metrics/{record_id}")
async def delete_body_metrics(record_id: str):
    """删除身体指标记录."""
    if body_metrics_manager.delete(record_id):
        return {"ok": True}
    return JSONResponse({"error": "记录不存在"}, status_code=404)


@app.get("/api/body-metrics/stats")
async def body_metrics_stats(period: str = Query("week")):
    """获取身体指标统计摘要 (含恢复分数和过度训练预警)."""
    return body_metrics_manager.get_stats(period)


@app.get("/api/body-metrics/trend")
async def body_metrics_trend(metric: str = Query("weight_kg"),
                             days: int = Query(30, ge=7, le=90)):
    """获取指标趋势数据, metric: weight_kg/resting_hr/sleep_hours/sleep_quality."""
    return body_metrics_manager.get_trend(metric, days)


# ===== 跑鞋管理 API =====

class ShoeRequest(BaseModel):
    brand: str = ""
    model: str = ""
    color: str = ""
    purchase_date: str = ""
    shoe_type: str = "daily"
    current_mileage_km: float = 0
    retired: bool = False


@app.get("/api/shoes")
async def list_shoes():
    """获取所有跑鞋列表."""
    return shoe_manager.list_all()


@app.post("/api/shoes")
async def create_shoe(req: ShoeRequest):
    """创建新跑鞋."""
    shoe = shoe_manager.create(
        brand=req.brand,
        model=req.model,
        color=req.color,
        purchase_date=req.purchase_date,
        shoe_type=req.shoe_type,
        current_mileage_km=req.current_mileage_km,
    )
    return shoe


@app.put("/api/shoes/{shoe_id}")
async def update_shoe(shoe_id: str, req: ShoeRequest):
    """更新跑鞋信息."""
    shoe = shoe_manager.update(
        shoe_id,
        brand=req.brand,
        model=req.model,
        color=req.color,
        purchase_date=req.purchase_date,
        shoe_type=req.shoe_type,
        current_mileage_km=req.current_mileage_km,
        retired=req.retired,
    )
    if shoe is None:
        return JSONResponse({"error": "跑鞋不存在"}, status_code=404)
    return shoe


@app.delete("/api/shoes/{shoe_id}")
async def delete_shoe(shoe_id: str):
    """删除跑鞋."""
    if shoe_manager.delete(shoe_id):
        return {"ok": True}
    return JSONResponse({"error": "跑鞋不存在"}, status_code=404)


@app.get("/api/topics")
async def list_topics():
    """列出所有可用主题."""
    return [{"id": t["id"], "name": t["name"]} for t in TOPICS]


# ===== LLM 配置 API =====

class LLMConfigRequest(BaseModel):
    url: str = ""
    api_key: str = ""
    model: str = ""


@app.get("/api/llm-config")
async def get_llm_config():
    """获取 LLM 配置 (key 脱敏)."""
    config = load_llm_config()
    if not config:
        return {"configured": False, "presets": PRESETS}
    return {
        "configured": True,
        "url": config.get("url", ""),
        "api_key": mask_key(config.get("api_key", "")),
        "model": config.get("model", ""),
        "presets": PRESETS,
    }


@app.put("/api/llm-config")
async def update_llm_config(req: LLMConfigRequest):
    """保存 LLM 配置并热更新. api_key 为空时保留已存的 key."""
    # 如果 key 为空, 保留已保存的 key
    api_key = req.api_key
    if not api_key:
        existing = load_llm_config()
        if existing:
            api_key = existing.get("api_key", "")
        if not api_key:
            return JSONResponse({"ok": False, "message": "请输入 API Key"}, status_code=400)

    # 如果 url/model 为空, 也保留已保存的
    url = req.url or (load_llm_config() or {}).get("url", "")
    model = req.model or (load_llm_config() or {}).get("model", "")

    save_llm_config(url, api_key, model)

    # 热更新 answerer 的 LLM 客户端
    global answerer
    if answerer:
        answerer.llm_client = LLMClient(url=url, api_key=api_key, model=model)

    return {"ok": True, "message": "配置已保存"}


@app.delete("/api/llm-config")
async def remove_llm_config():
    """删除 LLM 配置, 回退到模板模式."""
    delete_llm_config()
    global answerer
    if answerer:
        answerer.llm_client = None
    return {"ok": True, "message": "已切换到模板模式"}


@app.post("/api/llm-config/test")
async def test_llm_config(req: LLMConfigRequest):
    """测试 LLM API 连通性. api_key 为空时用已保存的 key."""
    api_key = req.api_key
    url = req.url
    model = req.model

    # 字段为空时, 从已保存的配置中补全
    if not api_key or not url or not model:
        saved = load_llm_config()
        if saved:
            api_key = api_key or saved.get("api_key", "")
            url = url or saved.get("url", "")
            model = model or saved.get("model", "")

    if not api_key or not url or not model:
        return {"success": False, "message": "请先填写并保存 API 配置"}

    client = LLMClient(url=url, api_key=api_key, model=model)
    success, message = client.test()
    return {"success": success, "message": message}


def _local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


if __name__ == "__main__":
    import uvicorn

    port = 8000
    ip = _local_ip()
    print("=" * 46)
    print("  跑步AI教练 已启动 v2.1")
    print(f"  本机访问:   http://localhost:{port}")
    print(f"  局域网访问: http://{ip}:{port}")
    print("  手机访问: 手机与电脑连接同一 Wi-Fi，浏览器打开上面的局域网地址")
    print("=" * 46)
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
