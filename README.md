# my-first-repo

软件应用开发实践：**考研院校推荐系统**（Django + Vue 3 + 本地 Ollama）。

- 项目代码：[kaoyan-recommend](kaoyan-recommend)
- 运行说明、环境变量与接口清单：[kaoyan-recommend/README.md](kaoyan-recommend/README.md)

## 快速开始

```powershell
cd kaoyan-recommend
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

脚本会迁移数据库、导入示例院校、尝试启动 Ollama，并启动后端（8000）与前端（5173）。

## 说明

- 院校（Z / Y / W）与分数线为脱敏演示数据，不对应真实招生信息。
- AI 评估依赖本地 Ollama（默认 `qwen2.5:0.5b`）；模型不可用时自动回退为规则结论并明确标注。
