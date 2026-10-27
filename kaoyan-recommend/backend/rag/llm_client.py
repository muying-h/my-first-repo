"""LLM 调用封装（实验5 · 对应任务书2.1，延续实验4"AI 适配器"分层设计）。

- generate(): 本地 Ollama POST /api/generate，支持 JSON 结构化输出校验；
- embed():    本地 Ollama POST /api/embeddings，向量检索用；
- cloud_deepseek(): 云端 DeepSeek 调用记录（实验1确认 402，作"云端不可用→本地降级"证据）。

所有网络异常一律捕获并转为结构化返回，不向上层抛裸异常；
日志与返回值中不含任何 API Key（延续实验4脱敏原则）。
"""
import json
import os
import re
import time

import requests

from rag.config import (OLLAMA_BASE, GEN_MODEL, EMBED_MODEL, TEMPERATURE,
                        NUM_PREDICT, REQUEST_TIMEOUT, DEEPSEEK_BASE,
                        DEEPSEEK_MODEL)


def generate(prompt, model=GEN_MODEL, temperature=TEMPERATURE,
             num_predict=NUM_PREDICT, timeout=REQUEST_TIMEOUT,
             json_mode=False, base_url=None, num_ctx=None):
    """调用本地 Ollama 生成文本。返回结构化 dict，永不抛异常。

    返回字段：ok / text / error / json_valid / data /
              meta{model, prompt_chars, prompt_eval_count, eval_count,
                   eval_duration_ns, wall_seconds}
    """
    url_base = base_url or OLLAMA_BASE
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": temperature, "num_predict": num_predict},
    }
    if json_mode:
        payload["format"] = "json"          # Ollama 约束输出为合法 JSON
    if num_ctx:
        payload["options"]["num_ctx"] = num_ctx   # 实验6：Agent 多轮上下文需要更大窗口
    t0 = time.perf_counter()
    try:
        resp = requests.post(f"{url_base}/api/generate", json=payload,
                             timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
    except requests.exceptions.Timeout:
        return {"ok": False,
                "error": f"请求超时（>{timeout}s，model={model}）→ 已捕获，建议降级处理"}
    except requests.exceptions.ConnectionError:
        return {"ok": False,
                "error": (f"连接失败（{url_base} 不可达）：请确认 Ollama 已启动、"
                          f"端口正确（默认11434）或网络可用")}
    except requests.exceptions.RequestException as e:
        return {"ok": False, "error": f"请求异常：{type(e).__name__}: {e}"}

    text = (data.get("response") or "").strip()
    meta = {
        "model": model,
        "prompt_chars": len(prompt),
        "prompt_eval_count": data.get("prompt_eval_count"),   # 输入 token 数
        "eval_count": data.get("eval_count"),                 # 生成 token 数
        "eval_duration_ns": data.get("eval_duration"),        # 生成耗时（纳秒）
        "wall_seconds": round(time.perf_counter() - t0, 2),
    }
    result = {"ok": True, "text": text, "meta": meta}
    if json_mode:
        parsed = try_parse_json(text)
        result["json_valid"] = parsed is not None
        if parsed is not None:
            result["data"] = parsed
    return result


def try_parse_json(text):
    """宽松 JSON 校验：剥离代码围栏、截取首个 {...} 片段。

    0.5b 小模型偶发输出不规范，此函数做兜底解析；
    解析失败时由调用方回退为纯文本处理，保证链路不中断。
    """
    if not text:
        return None
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(t)
    except (json.JSONDecodeError, ValueError):
        m = re.search(r"\{.*\}", t, flags=re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except (json.JSONDecodeError, ValueError):
                return None
    return None


def embed(text, timeout=REQUEST_TIMEOUT, base_url=None):
    """文本 → 向量（nomic-embed-text，768维）。失败返回 {"ok": False, "error": ...}。"""
    url_base = base_url or OLLAMA_BASE
    try:
        resp = requests.post(f"{url_base}/api/embeddings",
                             json={"model": EMBED_MODEL, "prompt": text},
                             timeout=timeout)
        resp.raise_for_status()
        vec = resp.json().get("embedding")
        if not vec:
            return {"ok": False, "error": "嵌入结果为空"}
        return {"ok": True, "vector": vec}
    except requests.exceptions.Timeout:
        return {"ok": False, "error": f"嵌入请求超时（>{timeout}s）"}
    except requests.exceptions.ConnectionError:
        return {"ok": False, "error": f"嵌入连接失败（{url_base} 不可达）"}
    except requests.exceptions.RequestException as e:
        return {"ok": False, "error": f"嵌入请求异常：{type(e).__name__}: {e}"}


def cloud_deepseek(prompt, timeout=30):
    """云端 DeepSeek 调用记录。

    实验1结论：账户余额不足，预期返回 HTTP 402 Insufficient Balance。
    本函数仅做状态码记录，用作"云端不可用→本地降级"的实验证据；
    API Key 从环境变量 DEEPSEEK_API_KEY 读取，任何日志不打印密钥。
    """
    key = os.environ.get("DEEPSEEK_API_KEY", "")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    body = {"model": DEEPSEEK_MODEL,
            "messages": [{"role": "user", "content": prompt}]}
    try:
        resp = requests.post(f"{DEEPSEEK_BASE}/chat/completions",
                             json=body, headers=headers, timeout=timeout)
        safe_body = resp.text[:400]
        return {"ok": resp.status_code == 200,
                "status_code": resp.status_code,
                "text": safe_body}
    except requests.exceptions.RequestException as e:
        return {"ok": False, "status_code": None,
                "error": f"{type(e).__name__}: {e}"}
