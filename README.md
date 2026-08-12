# 跑步 AI 教练

一个极简风格的跑步训练管理 Web 应用：记录跑步/力量/热身训练、追踪身体指标与跑鞋磨损，并由内置的跑步知识库（BM25 + Rerank）驱动的 AI 教练进行问答与指导。

UI 采用 Minimalism 设计语言：纯黑白灰、细线分隔、留白驱动，安静且无视觉噪音。

## 功能

- **训练记录**：跑步（轻松跑/节奏跑/间歇/长距离/比赛/恢复）、力量训练（胸/背/腿/核心/肩/臂）、热身与拉伸引导。
- **身体指标**：体重、静息心率、睡眠、心情的录入与趋势（SVG 折线），自动计算恢复分数与过度训练预警。
- **跑鞋管理**：里程累加、退役状态、约 800km 更换预警。
- **AI 教练**：基于本地跑步书籍知识库的检索增强问答（SSE 流式输出），可按你的训练/身体/跑鞋数据给出个性化建议。
- **档案与设置**：个人资料、身体指标、跑鞋、LLM 接入设置。

## 技术栈

- 后端：FastAPI + Uvicorn，JSON 文件存储（懒加载内存缓存）
- 前端：原生 HTML / CSS / JS（无框架），SVG 自绘图表
- 检索：BM25 + 关键词扩展 + 重排序（见 `knowledge/`）
- 部署：Render（Python Web 服务）

## 目录结构

```
running-coach/
├── app.py                  # FastAPI 入口，挂载 API 与静态资源
├── knowledge/              # 检索 / 知识库 / 各数据管理器
│   ├── bm25.py
│   ├── searcher.py
│   ├── answerer.py         # AI 教练回答编排（注入训练/身体/跑鞋上下文）
│   ├── llm_client.py       # OpenAI 兼容 LLM 客户端 + 配置读写
│   ├── *manager.py         # 训练/力量/身体/跑鞋/笔记/档案 等管理器
│   └── ...
├── static/                 # 前端（index.html / css / js）
├── data/                   # 运行时数据（已 gitignore，含密钥，勿提交）
├── requirements.txt
├── render.yaml             # Render 部署蓝图
└── llm_config.example.json # LLM 配置示例
```

## 本地运行

```bash
cd running-coach
pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8765
```

打开 http://127.0.0.1:8765

## 配置 LLM（AI 教练）

AI 教练需要一个 OpenAI 兼容的 LLM 端点。有两种方式：

1. **应用内配置（推荐）**：进入「档案 → AI 设置」，填写 API 地址、Key、模型，保存即可（配置写入 `data/llm_config.json`，该文件已被 gitignore，不会进入仓库）。
2. **手动放置**：复制 `llm_config.example.json` 为 `data/llm_config.json` 并填入真实值。

> ⚠️ 安全提醒：`data/llm_config.json` 包含你的真实 API Key，**请勿提交到任何公开仓库**。本项目 `.gitignore` 已将其排除。

## 部署到 Render

1. 将本仓库推送到 GitHub。
2. 在 Render 新建 **Blueprint** 或 **Web Service**，关联该 GitHub 仓库。
3. `render.yaml` 已声明：Python 运行时、安装依赖、以 `uvicorn app:app --host 0.0.0.0 --port $PORT` 启动。
4. 部署完成后，在应用内「AI 设置」中填写 LLM 配置即可使用。

> 说明：Render 免费版文件系统为临时存储，重启/重新部署后 `data/` 会重置。若需持久化训练数据，请为服务挂载 **Persistent Disk**，或在每次部署后于应用内重新配置 LLM。

## 许可证

仅供个人学习与非商业使用。
