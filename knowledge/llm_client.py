"""OpenAI 兼容格式的 LLM 客户端 — 支持 豆包/Deepseek/通义/Kimi/OpenAI 等.

使用 urllib, 无需额外安装 requests.
配置存储在 data/llm_config.json.
"""

import json
import os
import urllib.request
import urllib.error


CONFIG_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
)
CONFIG_FILE = os.path.join(CONFIG_DIR, "llm_config.json")

# 常见服务商默认配置, 方便用户快速选择
PRESETS = [
    {"name": "Deepseek", "url": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
    {"name": "豆包(Doubao)", "url": "https://ark.cn-beijing.volces.com/api/v3", "model": "doubao-pro-32k"},
    {"name": "通义千问", "url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-turbo"},
    {"name": "Kimi(Moonshot)", "url": "https://api.moonshot.cn/v1", "model": "moonshot-v1-8k"},
    {"name": "OpenAI", "url": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
    {"name": "自定义", "url": "", "model": ""},
]


def load_config():
    """加载 LLM 配置, 返回 dict 或 None."""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return None
    return None


def save_config(url, api_key, model):
    """保存 LLM 配置."""
    os.makedirs(CONFIG_DIR, exist_ok=True)
    config = {"url": url, "api_key": api_key, "model": model}
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
    return config


def delete_config():
    """删除 LLM 配置."""
    if os.path.exists(CONFIG_FILE):
        os.remove(CONFIG_FILE)


def mask_key(key):
    """脱敏显示 API Key."""
    if not key or len(key) <= 8:
        return "****" if key else ""
    return key[:4] + "****" + key[-4:]


class LLMClient:
    """OpenAI 兼容格式的 LLM 客户端."""

    def __init__(self, url, api_key, model, timeout=60):
        self.url = url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def chat_stream(self, messages, temperature=0.7, max_tokens=2000):
        """流式调用 chat/completions, 逐 token yield 字符串.

        使用 urllib 逐行读取 SSE 响应 (OpenAI 兼容格式 stream:true).
        遇到 [DONE] 终止. 网络错误抛 Exception, 由调用方处理回退.
        """
        endpoint = f"{self.url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "Accept": "text/event-stream",
            },
            method="POST",
        )

        # 流式场景用更长超时 (socket 级, 每次 read 之间)
        with urllib.request.urlopen(req, timeout=max(self.timeout, 120)) as resp:
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                chunk = line[5:].lstrip()
                if chunk == "[DONE]":
                    break
                try:
                    obj = json.loads(chunk)
                    choices = obj.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {})
                    content = delta.get("content")
                    if content:
                        yield content
                except (json.JSONDecodeError, KeyError, IndexError):
                    continue

    @classmethod
    def from_config(cls):
        """从配置文件创建实例, 如果未配置返回 None."""
        config = load_config()
        if not config or not config.get("url") or not config.get("api_key"):
            return None
        return cls(
            url=config["url"],
            api_key=config["api_key"],
            model=config.get("model", ""),
        )

    def chat(self, messages, temperature=0.7, max_tokens=2000):
        """调用 chat/completions 接口.

        Args:
            messages: [{"role": "system"/"user"/"assistant", "content": "..."}]
            temperature: 0-1
            max_tokens: 最大生成 token 数

        Returns:
            str: LLM 生成的文本

        Raises:
            Exception: API 调用失败时抛出, 含错误信息
        """
        endpoint = f"{self.url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                return body["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8")[:300]
            except Exception:
                pass
            raise Exception(f"API 返回错误 {e.code}: {err_body}") from e
        except urllib.error.URLError as e:
            raise Exception(f"网络连接失败: {e.reason}") from e
        except (KeyError, IndexError) as e:
            raise Exception(f"API 响应格式异常: {e}") from e

    def test(self):
        """测试 API 连通性, 返回 (success, message)."""
        try:
            reply = self.chat(
                [{"role": "user", "content": "你好, 请回复 OK"}],
                temperature=0,
                max_tokens=10,
            )
            return True, f"连接成功, 模型回复: {reply[:50]}"
        except Exception as e:
            return False, str(e)

    def is_available(self):
        """检查是否可用."""
        return bool(self.url and self.api_key and self.model)
