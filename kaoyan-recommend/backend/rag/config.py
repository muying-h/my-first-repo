"""RAG 模块全局配置（实验5）。

模型与参数集中管理，便于对比测试时 A/B 两组"同参数"复现。
所有配置均可通过环境变量覆盖，默认值与实验1/实验4保持一致。
"""
import os

# ---- Ollama 本地服务（实验1已部署，默认端口11434）----
OLLAMA_BASE = os.environ.get("OLLAMA_BASE", "http://localhost:11434")
GEN_MODEL = os.environ.get("RAG_GEN_MODEL", "qwen2.5:0.5b")        # 生成模型（实验1已验证可用）
EMBED_MODEL = os.environ.get("RAG_EMBED_MODEL", "nomic-embed-text")  # 嵌入模型（向量检索用）

# ---- 生成参数（对比测试 A/B 两组保持一致，见报告3.5节）----
TEMPERATURE = 0.7
NUM_PREDICT = 256            # 最大生成 token 数
REQUEST_TIMEOUT = 60         # 正常请求超时（秒）

# ---- 检索参数 ----
TOP_K = 3                    # Top-k，取值理由见报告3.4节
SIM_THRESHOLD = 0.5          # 初版：单路余弦阈值（经样例检查发现误放行，见报告3.4节）
FINAL_THRESHOLD = 0.5        # 校准版：综合分阈值（0.6×余弦+0.4×关键词），
                             # 要求语义与关键词双信号，低于视为资料不相关
CONTEXT_MAX_CHARS = 1200     # 注入模型的上下文长度上限（字符）

# ---- 云端模型（实验1确认余额不足402，此处仅作"云端不可用→本地降级"证据记录）----
DEEPSEEK_BASE = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-chat"
