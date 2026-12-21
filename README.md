# 考研院校推荐系统

软件应用开发课程实践作品：面向计算机类考研学生的择校辅助工具。录入本科背景与初试预估分后，
先得到**可解释的规则初筛清单**，再对目标院校发起 **AI 报考把握评估**——结论由规则判定，
依据可追溯、校验逐条可见，结果可编辑、转人工、保存与复核。

技术栈：Django + Django REST Framework + SQLite ｜ Vue 3 + Vite ｜ 本地 Ollama（默认 `qwen2.5:0.5b`）+ 本地知识库检索

<p align="center">
  <img src="kaoyan-recommend/docs/screenshots/01-home.png" alt="首页" width="47%">
  &nbsp;
  <img src="kaoyan-recommend/docs/screenshots/02-result.png" alt="评估结果页" width="47%">
</p>

<p align="center">
  <sub>左：规则初筛（不调用模型，毫秒级返回）　右：评估结果（结论印章、分差刻度、依据与五类程序校验）</sub>
</p>

## 它解决什么

择校建议最容易出问题的地方不是“说得不好听”，而是**把没有的东西写出来**。所以这个项目的顺序是：
先用规则完成裁决（分数与复试线的分差），再用本地资料检索提供证据，最后才让模型把结论讲清楚。
模型的输出必须通过五类程序校验才会展示；不通过就回退规则结论并明确标注，而不是让用户看到一段
“看起来合理”的文字。

- **规则初筛**：按院校层次、地域匹配、成绩排名打分排序，每条都带可读理由与缺失提示。
- **任务化集成**：任务编号、等待/处理中/成功/失败/取消状态、刷新恢复、幂等提交、取消与迟到结果丢弃。
- **可复核**：结果页给出依据来源（`[来源n]` → 文件定位与片段编号）、五类校验逐条结果、任务号/调用次数/耗时。
- **人工接力**：编辑并保存修改稿（二次确认，不覆盖 AI 原始结果）、转人工备注、放弃结果。

## 快速开始（Windows）

双击 `kaoyan-recommend/启动.bat`，脚本会依次检查 Python 与 Node.js、创建虚拟环境并安装依赖、
迁移数据库、导入示例院校、自动创建演示审核员（`reviewer / Kaoyan@2026`）、自动安装前端依赖、
尝试启动 Ollama，最后拉起后端（8000）与前端（5173）。审核台在 http://127.0.0.1:5173/review 。
停止服务双击 `停止.bat`。

只检查环境、不启动服务：

```powershell
cd kaoyan-recommend
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -CheckOnly
```

更多说明（目录结构、环境变量、接口清单、测试用例）：[kaoyan-recommend/README.md](kaoyan-recommend/README.md)

## 可信度是怎么被检验的

除了常规的正确率，项目还回答了“结论为什么可能不可信、护栏本身有没有用”。所有实验都在
[experiments/](kaoyan-recommend/experiments) 下，可复现、不依赖数据规模：

| 实验 | 结论 | 位置 |
| --- | --- | --- |
| 护栏变异测试 | 20/20 捕获已知坏输出、0/20 误杀已知好输出 | [exp11](kaoyan-recommend/experiments/exp11/README.md) |
| 不确定性按层归因 | 6 类故障 × 若干样本，30/30 归因到正确层（证据/规则/表达） | [uncertainty.py](kaoyan-recommend/backend/advisor/uncertainty.py) |
| 分数—结论曲线 | 250→400 扫描，切换点 298/308/323，可给“差几分”的反事实 | `exp11_score_curve.py` |
| 语义不变性 | 48 次改写检索院校命中 100%；40 次完整链路结论 8/8 一致 | `exp11_invariance.py`、`exp11_generation_invariance.py` |
| 结论回归 diff | 改一条复试线，12 条固定用例里 6 条翻转并列出复核清单 | `exp11_regression.py` |
| 安全测试 | 16/16 通过：越界、注入、脱敏、限流、隔离、依赖与密钥 | [exp10](kaoyan-recommend/experiments/exp10/README.md) |
| 经验库零影响 | 索引哈希一致、金丝雀命中 0、判定字段零差异 | [exp13](kaoyan-recommend/experiments/exp13/README.md) |
| 规则层穷举 | 3 校 × 250–400 每一分，453/453 通过（单调、完备、跨校可比） | `exp13_rule_properties.py` |
| 假资料认输 | 伪造简章让结论从保底降为稳妥，五类校验查不出“资料是假的” | `exp13_false_source.py` |
| 论坛与投币 | 14/14：投币/同问去重、举报脱敏与管理员处置、驳回退币并结案、审核员不能投稿、关键词搜索、管理员登录与审核留痕、索引哈希不变、投稿仍是注入+脱敏 | [exp14](kaoyan-recommend/experiments/exp14/README.md) |

结果页会把每条结论的“不确定性画像”和“结论在什么情况下失效”一起展示，
所以用户看到的不是一个置信度分数，而是这条结论的不可信来自资料、规则还是模型。

![不确定性画像与失效条件](kaoyan-recommend/docs/screenshots/03-uncertainty.png)

## 社区功能：只做“署名投稿”，不做“贴吧”

平台化的第一版只加了一层**投稿式经验库**（`backend/contrib/`）：经验共享以“署名 + 审核状态 + 来源等级”
的方式接入，结论与依据不受影响。互助问答与实时社区暂不实现，原因写在这一节末尾。

![相关经验（用户投稿）](kaoyan-recommend/docs/screenshots/04-community.png)

| 能力 | 做法 | 边界 |
| --- | --- | --- |
| 投稿 | `POST /api/contrib/posts`，默认 `pending` | 审核通过才展示；不写具体分数 |
| 互动 | 投币（每访客每帖 1 币）+ 同问（每访客每帖 1 次）+ 获币榜 | 只聚合展示，不可兑换、无特权、不参与判定 |
| 举报 | `POST /api/contrib/posts/<id>/report`，每人每帖 1 次，说明先脱敏再入库 | 不自动下架，必须管理员在审核台填写原因驳回 |
| 审核 | `/review` 审核台：管理员登录后通过/驳回，记录 `reviewed_by`、`reviewed_at`、`review_note`；驳回时退回研币并结案举报 | 普通用户匿名；未登录 401、非 staff 403；审核员账号不能投稿（403） |
| 展示 | 结果页“相关经验（用户投稿·未参与本次判定）”，论坛标注“未经核验” | 投稿**不进入检索**，模型看不到 |
| 防护 | 复用注入检测、PII 脱敏、按访客限流；页面声明 18+ 与隐私提示 | 正文里的手机号/邮箱入库前变占位符 |
| 数据 | 3 条示例投稿（`contrib/migrations/0002_seed.py`） | 示例数据，非真实考生经验 |

**为什么不做贴吧式讨论、实时私聊**：贴吧的核心是匿名、实时、难以追责，而本项目的卖点是“每条结论可追责”。
引入匿名 UGC 会让实验10 中“visitor_id 可伪造”从可接受折中变成高危项，且审核是纯人工成本。
因此社区内容被降级为**证据层的非权威来源**：能帮人，但不影响任何一条判断。

## 说明

- 院校（Z / Y / W）与分数线为**脱敏演示数据**，不对应真实招生信息；请以院校研究生院官网为准。
- AI 评估依赖本地 Ollama；模型不可用或输出未通过校验时，自动回退为规则结论并明确标注 `degraded`。
- 涉及重大决定时建议转人工核对，软件不替代任何官方口径。
