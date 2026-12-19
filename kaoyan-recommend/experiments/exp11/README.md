# 实验11 可信度评测（kaoyan-recommend）

本目录保存实验11 的六项评测脚本与结果，对应报告第四章 4.7–4.9 节的全部数据。
所有实验都满足三条：能落到代码、能产出表或图、不依赖数据规模。

## 目录

```
experiments/exp11/
├── exp11_guard_mutants.py            # 护栏变异测试（不调模型）
├── exp11_uncertainty.py              # 不确定性按层归因 + 归因混淆矩阵（不调模型）
├── exp11_score_curve.py              # 分数—结论曲线与反事实（不调模型）
├── exp11_invariance.py               # 检索层语义不变性（只调嵌入模型）
├── exp11_generation_invariance.py    # 生成层语义不变性（40 次完整链路）
├── exp11_decoupling.py               # 表达质量/判断质量解耦 2×2（读已有评测日志）
├── exp11_regression.py               # 知识库更新的结论回归 diff（不调模型）
├── exp11_band_calibration.py         # 边界带宽度校准：提示率 vs 漏检率（不调模型）
└── results/
    ├── guard-mutants/                # summary.json + cases.json
    ├── attribution/
    ├── score-curve/                  # 含 curve.json 与 curve.png
    ├── invariance/
    ├── generation/
    ├── decoupling/                   # 含 matrix.json 与 decoupling.png
    ├── regression/
    └── band-calibration/
```

## 运行

都在 `kaoyan-recommend/backend` 目录下执行（脚本会自动把 backend 加入 `sys.path`）：

```powershell
python ../experiments/exp11/exp11_guard_mutants.py
python ../experiments/exp11/exp11_uncertainty.py
python ../experiments/exp11/exp11_score_curve.py
python ../experiments/exp11/exp11_regression.py
python ../experiments/exp11/exp11_band_calibration.py
python ../experiments/exp11/exp11_decoupling.py      # 依赖实验9 的评测日志
python ../experiments/exp11/exp11_invariance.py      # 需 Ollama + nomic-embed-text
python ../experiments/exp11/exp11_generation_invariance.py   # 需 Ollama + qwen2.5:0.5b
```

前五项不调用生成模型，秒级到分钟级可复现；后两项依赖本地模型，约 1 分钟与 10 分钟。

## 结果一览

| 实验 | 结果 | 说明 |
| --- | --- | --- |
| 护栏变异测试 | 20/20 捕获，0/20 误杀 | 五类校验各 4 条变异体；过程中发现并修掉两处真实漏检 |
| 归因混淆矩阵 | 30/30 归因正确 | 6 类故障 + 4 对照 + 2 复合；另有 17/17 失效条件可证伪 |
| 分数—结论曲线 | 切换点 298 / 308 / 323 | 330 分：距复试线 +22，比保底线高 7 分，再涨 8 分掉档 |
| 检索层语义不变性 | 48 次检索：可用 97.9%、取件一致 93.8%、院校命中 100% | 错别字与中英夹杂最弱，但院校从未跟丢 |
| 生成层语义不变性 | 8 个画像 × 5 种表述，结论 8/8 一致 | 40 次真实调用中首轮通过 13 次、16 次回退规则结论 |
| 解耦 2×2 | 0.5b 纯模型 7.7% → 三层完整 100% | 引用规范 ≠ 结论可靠 |
| 结论回归 diff | 12 条中 6 条翻转、8 条需复核，未涉及的 4 条不受影响 | 知识库版本与规则版本一并记入指纹 |
| 边界带校准 | ±5 分：提示率 21.2%、漏检 0；±3 分漏检 30% | 30 个“上下 5 分就换档”的敏感点，全量扫描 151 个分数 |

## 与报告的关系

- 表 4-5（归因混淆矩阵）、表 4-6（护栏变异）、表 4-7（语义不变性）、表 4-8（结论 diff）
  分别读取 `results/attribution`、`results/guard-mutants`、`results/invariance`、`results/regression`；
- 图 4-6、图 4-7 由 `exp11_score_curve.py` 与 `exp11_decoupling.py` 生成；
- 代码侧的归因与失效条件实现在 `backend/advisor/uncertainty.py`，
  由 `advise_v10` 与降级路径调用，结果页“不确定性画像 / 结论在什么情况下失效”两块直接来自该模块。

## 边界说明

边界带用的是描述性校准（在规则层上穷举），不是 conformal：后者需要独立校准集与交换性假设，
样例集规模不足，做法写在 `exp11_band_calibration.py` 末尾。

拒答、选择性预测、不确定性分解、conformal prediction 都已有研究；本目录不主张首创，
只主张在择校决策场景下把这些做成可运行、可演示、可复现的工程实现，并给出上表中的量化证据。
