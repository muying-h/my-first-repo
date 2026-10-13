"""命令行入口（实验5 · 对应任务书2.6"提供命令行入口"）。

用法（在 backend/ 目录下）：
    python manage.py rag_ask "W大学计算机技术2025年复试线是多少？"
输出：回答 + 出处列表；模型失败时输出降级提示。
"""
from django.core.management.base import BaseCommand

from rag.answer import ask


class Command(BaseCommand):
    help = 'RAG 问答演示：python manage.py rag_ask "问题"'

    def add_arguments(self, parser):
        parser.add_argument("question", type=str, help="用户问题")

    def handle(self, *args, **options):
        question = options["question"].strip()
        self.stdout.write(f"【问题】{question}\n")
        result = ask(question, verbose=False)

        if not result.get("ok", True):
            self.stderr.write(self.style.ERROR(
                f"[降级] AI服务暂不可用：{result.get('error')}"))
            self.stderr.write("（已按实验3 NFR7 降级路径处理，请稍后重试）")
            return

        self.stdout.write(self.style.SUCCESS("【回答】"))
        self.stdout.write(result["answer"])

        if result.get("sufficient"):
            self.stdout.write("\n【出处】")
            for s in result.get("sources", []):
                self.stdout.write(
                    f"  {s['no']} {s['chunk_id']} 《{s['title']}》"
                    f"（{s['source']}）")
        else:
            self.stdout.write("\n【提示】知识库中未找到可用资料，"
                              "请补充资料后重新运行 python rag/build_kb.py")
