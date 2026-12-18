"""实验7 顾问原型配置（对应任务书 2.3：模型、Prompt 参数与阈值集中管理）。

版本与参数分离：代码里不写死模型名与阈值，换模型/改阈值只改本文件，
两轮迭代的差异全部落在 CONFIG_VERSION 与下方常量上，便于同集复测。
密钥类信息一律从环境变量读取，不写入代码、不提交仓库。
"""
import os

# ---- 版本标识（写入每次运行日志，用于两轮对比）----
CONFIG_VERSION = os.environ.get("ADVISOR_CONFIG_VERSION", "v1.0")

# ---- 本地 Ollama（实验1已部署）----
OLLAMA_BASE = os.environ.get("OLLAMA_BASE", "http://localhost:11434")
# 默认与 启动.bat / README 保持一致：脚本只自动准备 qwen2.5:0.5b；
# 想换更大模型用 ADVISOR_GEN_MODEL=qwen2.5:1.5b（表达更顺，但结论仍由规则给出）。
GEN_MODEL = os.environ.get("ADVISOR_GEN_MODEL", "qwen2.5:0.5b")
EMBED_MODEL = os.environ.get("ADVISOR_EMBED_MODEL", "nomic-embed-text")

# ---- 生成参数 ----
TEMPERATURE = 0.2          # 结构化输出，降低随机性（v0.9 为 0.7，见迭代记录）
NUM_PREDICT = int(os.environ.get("ADVISOR_NUM_PREDICT", "400"))
NUM_CTX = 4096             # 上下文窗口（资料 3 段 + 画像 + 规则）
REQUEST_TIMEOUT = 90       # 单次模型调用超时（秒）
MAX_ATTEMPTS = 2           # 校验失败后的最大尝试次数（含首次）

# ---- 实验9 评测用开关（默认值与实验8一致，不改变原有行为）----
# Prompt 变体：v10 为实验7/8 版本；v11 为实验9 第一轮精简版
PROMPT_VARIANT = os.environ.get("ADVISOR_PROMPT_VARIANT", "v10")
# 第二轮：程序侧引用回填与“待核实”提示前置（默认关闭）
AUTO_REPAIR = os.environ.get("ADVISOR_AUTO_REPAIR", "0") == "1"

# ---- 检索参数（与实验5一致，便于引用同一套索引）----
TOP_K = int(os.environ.get("ADVISOR_TOP_K", "3"))
FINAL_THRESHOLD = 0.5      # Top1 综合分（0.6×余弦+0.4×关键词）低于此值视为资料不足
CONTEXT_MAX_CHARS = 1200

# ---- 结论判定阈值（程序复核用，单位：分）----
GAP_SAFE = 15              # 分差 ≥ 15 判"保底"
GAP_MATCH = 0              # 0 ≤ 分差 < 15 判"稳妥"；-10 ≤ 分差 < 0 判"冲刺"
GAP_RISK = -10             # 分差 < -10 判"不建议"

# ---- 结论枚举（模型输出必须落在该集合内）----
VERDICTS = ["保底", "稳妥", "冲刺", "不建议"]
STATUS_OK = "ok"
STATUS_NEED_INFO = "need_info"
STATUS_NO_DATA = "no_data"
STATUS_OUT_OF_SCOPE = "out_of_scope"
STATUS_FALLBACK = "fallback"
STATUS_INVALID = "invalid"
