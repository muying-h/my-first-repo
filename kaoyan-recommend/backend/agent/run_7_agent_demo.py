"""实验6 · 正常流程演示（任务书2.3/2.6：正常流程必须真实调用模型与工具）。

运行方式（在 backend 目录下）：
    python agent/run_7_agent_demo.py

任务：统计2025年样例库全部院校复试线，计算平均分，找出最高/最低，
     经用户确认后写入报告 score_summary.md，最后给出结论。
成功标准由 harness.build_success_check 在程序侧核对（工具数据 + 报告文件 + 回答数字）。
"""
import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from agent import tools                                   # noqa: E402
from agent.harness import AgentHarness, build_success_check  # noqa: E402

TASK = {
    "code": "A7",
    "goal": ("统计2025年样例库中全部院校的复试线：先用 query_admissions 查询2025年数据，"
             "再用 compute_stats 计算平均分与最高/最低分，经用户确认后用 save_report 写入"
             "报告 score_summary.md，最后用 final 给出结论（含最高院校、最低院校与平均分）。"),
    "checklist": ["query_admissions", "compute_stats", "save_report"],
    "hints": {
        "query_admissions": '调用 query_admissions，args={"year": 2025}',
        "compute_stats": ('调用 compute_stats，values 用第1步返回的三条复试线，'
                          'metric="all"，precision=2'),
        "save_report": ('调用 save_report，filename="score_summary.md"，'
                        'content 写最高分、最低分与平均分三项结论'),
    },
}

EXPECT_SCORES = {"Z大学": 345, "W大学": 308}
EXPECT_MEAN = round((345 + 320 + 308) / 3, 2)            # 324.33


def confirm(name, args):
    """人工确认：执行前展示操作内容与影响，明确同意才执行。"""
    print("\n---------- 需要人工确认 ----------")
    print(f"工具：{name}")
    print(f"目标目录：{tools.WORKSPACE}（白名单内，仅可写 .md）")
    print(f"参数：{str(args)[:300]}")
    print("影响：将在磁盘新建/覆盖一个报告文件；不修改样例数据库。")
    try:
        ans = input("是否同意执行？输入 y 同意，其他任意输入拒绝：").strip().lower()
    except EOFError:
        print("（无标准输入，按拒绝处理）")
        return False
    print(f"用户选择：{'同意' if ans in ('y', 'yes') else '拒绝'}")
    print("----------------------------------")
    return ans in ("y", "yes")


def main():
    success = build_success_check(EXPECT_SCORES, EXPECT_MEAN, require_report=True)
    agent = AgentHarness(TASK, success, max_steps=7, total_timeout=300,
                         model_timeout=120, max_model_retries=2,
                         max_check_repairs=1, confirm_fn=confirm,
                         confirm_timeout=120)
    result = agent.run()
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
