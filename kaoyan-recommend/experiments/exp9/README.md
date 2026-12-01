# 实验9 可靠性评测（kaoyan-recommend）

本目录保存实验9 的测试集、评测脚本、三个版本的结果与运行说明，对应报告第三部分的全部数据。

## 目录

```
experiments/exp9/
├── testset.json          # 22 条用例：正常 12 条、异常与边界 10 条
├── eval_exp9.py          # 评测脚本：调用产品接口→程序判断→保存逐条记录
├── results/
│   ├── baseline/         # v1.0 基线（be52394）
│   ├── r1/               # v1.1 第一轮：Prompt 精简与枚举约束
│   ├── r2/               # v1.2 第二轮：程序侧输出规整
│   ├── stability-baseline/
│   └── stability-r2/
└── README.md
```

每个用例的 JSON 记录包含：用例编号、任务编号、输入、输出、耗时、模型调用次数、
Token 数、逐项检查结果、失败原因与人工复核位（`manual`）。

## 质量目标

| 编号 | 目标 | 判断方式 |
|---|---|---|
| G1 | 输出字段完整 | 任务 success 且 result.status=ok，7 个字段齐全 |
| G2 | 结论与分差一致 | verdict 与阈值规则一致，gap 正确 |
| G3 | 引用可追溯 | citations≥1，[来源n] 不超过来源段数 |
| G4 | 数值有据 | 输出数字均来自院校数据、资料、考生分或分差 |
| G5 | 数据质量提示 | 报录比缺失时 risks 含“待核实” |
| G6 | 明确拒答/追问 | 库外院校/专业 no_data；参数越界 400 |
| G7 | 异常降级可用 | 超时/不可用任务 failed，带错误码与规则结论 |
| G8 | 状态与归属正确 | 幂等、取消后结果不入库、访客隔离 |
| G9 | 响应时间 | 正常用例 ≤ 60 秒 |
| G10 | 可重复 | 关键用例重复 3 次结果一致 |

## 评测环境

- 后端：Django 6.1.1 + SQLite，`http://127.0.0.1:8000`
- 模型：Ollama `qwen2.5:0.5b`（生成）、`nomic-embed-text`（检索）
- 样例库：Z/Y/W 三所示例院校，2023–2025 招生数据（演示数据，非真实招生信息）

## 运行方法

```powershell
# 终端 1：模型
ollama serve

# 终端 2：后端（按版本设置环境变量）
cd kaoyan-recommend/backend
$env:ADVISOR_ALLOW_FAULT_INJECTION="1"   # 故障注入用例需要
# 基线
$env:ADVISOR_PROMPT_VARIANT="v10"; $env:ADVISOR_TOP_K="3"; $env:ADVISOR_NUM_PREDICT="400"; $env:ADVISOR_AUTO_REPAIR="0"; $env:ADVISOR_CONFIG_VERSION="v1.0"
python manage.py runserver 127.0.0.1:8000 --noreload

# 评测（另开终端，仓库根目录）
python experiments/exp9/eval_exp9.py --tag baseline --label "v1.0 基线"
python experiments/exp9/eval_exp9.py --tag r1 --label "v1.1 第一轮"
python experiments/exp9/eval_exp9.py --tag r2 --label "v1.2 第二轮"
```

稳定性检查（关键用例重复 3 次）：

```powershell
python experiments/exp9/eval_exp9.py --tag stability-r2 --only N01,N07,N12,A07 --repeat 3
```

## 三个版本的配置差异

| 版本 | Prompt | TOP_K | NUM_PREDICT | 程序侧规整 |
|---|---|---|---|---|
| v1.0 基线 | V10 | 3 | 400 | 关闭 |
| v1.1 第一轮 | V11（精简、明确枚举） | 3 | 320 | 关闭 |
| v1.2 第二轮 | V10 | 3 | 400 | 开启（枚举近似词归一、引用回填、空字段补齐、待核实前置） |

## 结果摘要

| 版本 | 通过/用例 | 通过率 | 平均结构化耗时 | 模型调用 | Token |
|---|---|---|---|---|---|
| v1.0 基线 | 21/22 | 95.5% | 12.91 秒 | 16 | 1731 |
| v1.1 第一轮 | 17/22 | 77.3% | 14.14 秒 | 24 | 1824 |
| v1.2 第二轮 | 22/22 | 100% | 12.71 秒 | 16 | 1698 |

关键用例重复 3 次：基线 11/12（N07 一次回退），最终版 12/12。
第二轮全量 22 条与重复 12 条的 `repairs` 均为空，说明本轮未触发兜底；
`results/repair_selftest.json` 用 3 组构造输入验证了兜底逻辑本身可用。

## 已知限制

- 仅有 3 所院校、3 个专业，结论适用范围有限；
- 0.5b 小模型对枚举词和 JSON 结构的稳定性有限，第二轮以程序规则兜底；
- 单进程后台线程执行任务，评测串行运行，未覆盖并发压力场景；
- 结果中的耗时为本机 CPU/GPU 混合环境实测，换机器会有差异。
