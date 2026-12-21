# 考研院校推荐系统

面向计算机类考研学生的择校辅助工具：录入本科背景与初试预估分后，先得到可解释的规则初筛清单，
再对目标院校发起 AI 报考把握评估，结果可编辑、转人工、保存与追溯。

> 本项目为软件工程课程实践作品。院校（Z / Y / W）与分数为**脱敏演示数据**，
> 不对应真实招生信息；AI 结论仅供参考，重要决定请以院校研究生院官网为准。

## 界面预览

<p align="center">
  <img src="docs/screenshots/01-home.png" alt="首页：规则初筛 + AI 评估两条入口" width="47%">
  &nbsp;
  <img src="docs/screenshots/02-result.png" alt="评估结果：结论印章、分差刻度、依据与程序校验" width="47%">
</p>

<p align="center">
  <sub>左：首页（规则初筛，不调用模型）　右：评估结果（结论由规则判定，依据可追溯，校验逐条可见）</sub>
</p>

## 功能

- **背景录入与规则初筛**：按院校层次、地域匹配、成绩排名打分排序，给出候选清单。
- **院校库**：3 所示例院校、3 个专业、2023–2025 三年复试线；支持按层次/地域筛选，可直接发起评估。
- **AI 报考评估**：基于本地知识库检索 + 本地模型生成结论、依据、风险与建议，展示来源与程序校验结果。
- **任务化集成**：任务编号、等待/处理中/成功/失败/取消状态、刷新恢复、幂等提交、取消与迟到结果丢弃、失败降级与重试。
- **人工接力**：可编辑并保存修改稿、转人工备注、放弃结果。
- **我的记录**：按浏览器匿名标识列出本机评估记录，支持单条删除与一键清空；后端可配置保留天数。

## 技术栈

| 层 | 技术 |
| --- | --- |
| 前端 | Vue 3 + Vite + vue-router + axios |
| 后端 | Django + Django REST Framework + SQLite |
| AI | 本地 Ollama（默认 `qwen2.5:0.5b`）+ 本地知识库检索（实验5 索引） |

## 目录结构

```
kaoyan-recommend/
├─ backend/
│  ├─ kaoyan/            # 配置（环境变量、CORS、日志）
│  ├─ profiles/          # 学生背景
│  ├─ universities/      # 院校/专业/招生数据与样例导入命令
│  ├─ recommend/         # 规则初筛引擎
│  ├─ rag/               # 知识库检索与索引
│  ├─ advisor/           # AI 顾问：原型、任务状态机、接口
│  ├─ contrib/           # 论坛投稿/投币/同问/举报与审核台接口
│  ├─ planning/          # 择校情报：资格体检/名额/成本/同分去向/简章变更（演示数据）
│  ├─ docs_kb/           # 样例知识库文档
│  └─ .env.example       # 环境变量示例
├─ frontend/
│  └─ src/
│     ├─ api.js          # 统一请求层（代理前缀、访客标识、错误提示）
│     ├─ views/          # 首页/背景/结果/院校库/评估/任务/记录
│     └─ styles/main.css # 全局样式
├─ 启动.bat / 停止.bat   # 双击启动与停止（Windows）
├─ docs/screenshots/     # 界面截图（README 预览用）
└─ start.ps1             # 一键启动脚本（供 bat 与命令行调用）
```

## 快速开始

### 方式一：双击启动（推荐，Windows）

解压后直接双击本目录下的 **`启动.bat`**，不需要打开命令行。脚本会依次完成：

1. 检查 Python 与 Node.js（缺失时给出中文提示）；
2. 首次运行创建 `.venv` 并安装 `backend/requirements.txt`（约 1—2 分钟）；
3. 迁移数据库、导入示例院校与择校情报演示数据（幂等，可重复执行）；
4. 自动创建演示审核员账号 `reviewer / Kaoyan@2026`（已有审核员则跳过）；
5. `frontend/node_modules` 不存在时自动 `npm install`；
6. 尝试启动 Ollama，并检查 `qwen2.5:0.5b` 是否已下载；
7. 拉起 Django（8000）与 Vite（5173），6 秒后打开浏览器。

审核台地址 http://127.0.0.1:5173/review 。改账号或密码时手动执行 `python manage.py create_reviewer 用户名 密码`；普通用户逛论坛仍然匿名，不需要注册登录。

停止服务：双击 **`停止.bat`**，或关闭新打开的两个命令行窗口。

只检查环境、不启动服务：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -CheckOnly
```

如虚拟环境要放到别处，可先指定解释器：

```powershell
$env:KAOYAN_PYTHON = "D:\path\to\python.exe"
```

### 方式二：手动启动

```powershell
# 1. 后端
cd backend
python manage.py migrate
python manage.py load_sample_data
python manage.py load_planning_demo
python manage.py ensure_reviewer
python manage.py runserver 127.0.0.1:8000

# 2. 前端（另开一个终端）
cd frontend
npm install
npm run dev
```

打开 http://127.0.0.1:5173 。

### 本地模型

AI 评估依赖 Ollama：

```powershell
ollama serve
ollama pull qwen2.5:0.5b
```

未启动模型时，规则初筛仍可正常使用；AI 评估会返回失败并给出规则降级结果与重试入口。

## 环境变量

在 `backend/.env` 中配置（参考 `.env.example`，该文件已被 `.gitignore` 忽略）：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | 演示密钥 | 部署时务必更换 |
| `DJANGO_DEBUG` | `0` | 置 `1` 开启调试页 |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | 局域网访问时追加本机 IP |
| `DJANGO_CORS_ORIGINS` | `http://localhost:5173,...` | 前端跨域来源 |
| `ADVISOR_TASK_TIMEOUT` | `150` | 单任务最长等待秒数 |
| `ADVISOR_RETENTION_DAYS` | `7` | 已结束任务保留天数 |
| `ADVISOR_ALLOW_FAULT_INJECTION` | `0` | 置 `1` 才允许 `simulate=timeout/error` |
| `OLLAMA_BASE` | `http://localhost:11434` | 模型服务地址 |
| `ADVISOR_GEN_MODEL` | `qwen2.5:0.5b` | 生成模型（本机也可用 `qwen2.5:1.5b`，表达更顺但更慢） |

前端请求前缀可用 `VITE_API_BASE` 覆盖（默认 `/api`，开发时由 Vite 代理到后端）。

## 主要接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/profile` | 创建背景，返回 `profile_id` |
| GET | `/api/profile/<id>` | 读取背景（表单预填） |
| POST | `/api/recommend` | 规则初筛，返回候选清单 |
| GET | `/api/universities/` | 院校/专业/招生数据 |
| POST | `/api/advisor/tasks` | 创建评估任务（202；幂等命中 200） |
| GET | `/api/advisor/tasks` | 当前访客的评估记录（需 `X-Visitor-Id`） |
| GET | `/api/advisor/tasks/<task_no>` | 查询任务状态与结果 |
| DELETE | `/api/advisor/tasks/<task_no>` | 删除单条记录 |
| DELETE | `/api/advisor/tasks` | 清空当前访客记录 |
| POST | `/api/advisor/tasks/<task_no>/cancel` | 取消 |
| POST | `/api/advisor/tasks/<task_no>/retry` | 重试/重新生成 |
| POST | `/api/advisor/tasks/<task_no>/save` | 保存人工修改稿 |
| POST | `/api/advisor/tasks/<task_no>/handoff` | 转人工 |
| POST | `/api/advisor/tasks/<task_no>/abandon` | 放弃结果 |
| GET | `/api/planning/programs` | 择校情报可选院校专业列表 |
| POST | `/api/planning/eligibility` | 报考资格体检（同等学力/毕业年限/四六级/跨考） |
| GET | `/api/planning/quota` | 统考名额计算：总计划−推免−专项 |
| GET | `/api/planning/cost` | 读研成本：三年净成本 |
| GET | `/api/planning/outcomes` | 同分去向聚合（演示数据） |
| GET | `/api/planning/changes` | 简章变更人话解释 |
| POST | `/api/contrib/feedback` | 意见台：匿名提交建议（脱敏、注入拦截、限流） |
| GET | `/api/contrib/feedback` | 意见台：公开已采纳建议（不展示昵称） |
| GET | `/api/contrib/admin/feedback` | 审核台：意见列表与数量（需管理员 Token） |
| POST | `/api/contrib/admin/feedback/<id>/handle` | 审核台：标记已阅/已采纳/不采纳并留痕 |

## 数据与隐私

- 不采集账号、手机号等身份信息；浏览器首次访问生成随机 `visitor_id` 存入 `localStorage`，仅用于记录归属。
- 任务只保存完成评估所需的输入与输出；删除按钮对应数据库物理删除。
- 清理过期数据：

```powershell
python manage.py advisor_cleanup --days 7
```

- 院校数据可用 `python manage.py load_sample_data` 重复执行（幂等），不会产生重复记录。
- 择校情报演示数据可用 `python manage.py load_planning_demo` 重复执行（幂等）；全部标为演示数据/官方公示（演示整理），不代表真实招生信息。

## 验证

```powershell
# 后端
python manage.py check
python manage.py test

# 前端
cd frontend
npm run build
```
