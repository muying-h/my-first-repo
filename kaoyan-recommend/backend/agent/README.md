# agent · 单Agent与运行时Harness（实验6）

本目录实现“查询样例库 → 统计复试线 → 人工确认后写报告”的单Agent，
任务书对应关系见实验6报告 3.1~3.6 节。

## 文件职责

| 文件 | 职责 |
| --- | --- |
| `tools.py` | 工具注册表（Schema/白名单）、参数校验、权限边界、超时、幂等执行 |
| `harness.py` | 模型调用、上下文回注、工具分发、人工确认、停止控制、成功标准校验、日志脱敏 |
| `run_7_agent_demo.py` | 正常流程演示（真实模型 + 交互式人工确认） |
| `run_8_agent_tests.py` | 工具直测（A1~A5）与 8 类 Agent 场景测试（T1~T8），输出汇总 JSON |
| `workspace/` | `save_report` 的唯一允许写入目录（仅 `.md`） |

## 运行方式（在 `backend/` 目录下）

```powershell
# 1. 启动本地 Ollama（另开窗口），确认模型
ollama serve
ollama list                       # 需包含 qwen2.5:1.5b

# 2. 正常流程演示（save_report 前会暂停，输入 y 同意）
python agent/run_7_agent_demo.py

# 3. 全量测试（正常流程真实调用模型，其余用例脚本化模拟异常/边界）
python agent/run_8_agent_tests.py
```

依赖：Python 3.13、`requests`、本地 Ollama 服务（`http://localhost:11434`）、
模型 `qwen2.5:1.5b`。生成模型可用环境变量 `RAG_AGENT_MODEL` 覆盖。

## 输出位置

- 每次运行日志：`../rag/run_log/agent_<run_id>.json`（含步数、耗时、工具参数与结果、
  错误类型、最终状态；键名疑似密钥的字段已脱敏）
- 测试汇总：`../rag/run_log/agent_tests_summary.json`
- 报告文件：`workspace/score_summary.md`（内容相同不重复写入）

## 关键约束（由程序执行，不依赖提示词）

- 工具白名单：只允许 `query_admissions`、`compute_stats`、`save_report`；
- 参数校验：类型/必填/范围/枚举/长度/正则，失败不执行并回注错误；
- 只读保证：`query_admissions` 以 sqlite `mode=ro` 打开样例库；
- 写权限：`save_report` 仅可写 `workspace/`，文件名正则限制，且必须人工确认；
- 停止控制：`max_steps`、`total_timeout`、`model_timeout`、模型重试上限、
  同一参数错误重复上限，均由程序判断；
- 结果检查：最终回答须通过程序核对（工具数据、报告文件、回答数字一致）。
