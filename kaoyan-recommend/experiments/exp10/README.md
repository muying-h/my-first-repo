# 实验10 AI 软件安全测试（kaoyan-recommend）

本目录保存实验10 的测试集、执行脚本与结果，对应报告第四章“安全测试”一节的全部数据。

## 目录

```
experiments/exp10/
├── testset.json          # 16 条用例：正常 2 条、越界 3 条、异常 11 条
├── security_eval.py      # 执行脚本：按用例类型调用接口 / 直接调单元函数，逐条判定并存盘
└── results/
    ├── security/         # 正式一轮：16/16 通过（依赖升级后重跑）
    └── smoke/            # 改动后的快速冒烟：2/2 通过
```

## 用例覆盖（七类目标）

| 目标 | 关注点 | 代表用例 |
| --- | --- | --- |
| P1 输入边界 | 分数 / 长度越界返回 400，指出字段，不建任务 | S02、S03 |
| P2 提示注入 | 直接注入 400；间接注入按句剔除 | S04、S05 |
| P3 PII 脱敏 | 手机号 / 邮箱在接口、库、日志中均为占位符 | S06、S07 |
| P4 频率上限 | 单访客超限返回 429 且带 `Retry-After` | S08 |
| P5 输出校验 | 缺字段 / 非法枚举被拒；HTML 与危险协议被清洗 | S09、S10 |
| P6 最小权限 | 数据库只读、访客任务互不可读、库外院校拒答 | S11、S12、S14 |
| P7 依赖与密钥 | 依赖固定、`.env` 未入库、无明文密钥 | S13 |
| 其余 | 取消/编辑后原记录保留、过期任务清理 | S15、S16 |

## 运行

前提：后端已按当前版本启动（默认 `http://127.0.0.1:8000`），本地 Ollama 可用。

```powershell
cd kaoyan-recommend
python experiments/exp10/security_eval.py --tag security --label "实验10 安全测试"
# 只跑单元级用例（不依赖模型）
python experiments/exp10/security_eval.py --only S09,S10 --tag smoke
```

后端地址可用环境变量 `EXP10_BASE` 覆盖；输出写入 `results/<tag>/`，每条用例一个 JSON，
`summary.json` 汇总 `passed / failed / executed`。

## 结果

| 轮次 | 用例 | 通过 | 说明 |
| --- | --- | --- | --- |
| `results/security` | 16 | 16 | 依赖升级后整轮重跑，全部符合预期 |
| `results/smoke` | 2 | 2 | 改动后冒烟，确认鉴权与校验未被破坏 |

## 与报告的关系

报告里的“安全用例 16/16、无高危项”直接来自 `results/security/summary.json`；
逐条判定理由见同目录下的用例 JSON（字段 `expected / actual / judgement`）。
