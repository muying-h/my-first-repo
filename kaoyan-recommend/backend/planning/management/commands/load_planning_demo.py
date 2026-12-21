"""导入择校情报演示数据（幂等）：资格规则、名额、成本、简章变更、同分去向样本。

用法（backend 目录）：
  python manage.py load_planning_demo
"""
from datetime import date

from django.core.management.base import BaseCommand

from planning.models import ChangeEvent, ProgramFact, ScoreOutcome

FETCHED = date(2026, 12, 1)

PROGRAMS = [
    dict(
        university="W大学", major="计算机技术", year=2025,
        enrollment_total=60, recommended_exempt=15, special_plan=5,
        tuition_per_year=10000, scholarship_per_year=8000,
        dorm_available=True, dorm_per_year=1200, years=3,
        accepts_equal_education=True,
        equal_education_extra="加试两门本科主干课程（数据结构、操作系统）",
        cet4_required=False, cet6_required=False, graduation_years_required=2,
        accepts_cross_major=True, cross_major_note="接受跨考，入学后需补修程序设计基础",
        source_level="官方公示", source_note="2025 年硕士招生简章与专业目录（演示整理）",
        fetched_at=FETCHED,
    ),
    dict(
        university="Y大学", major="软件工程", year=2025,
        enrollment_total=50, recommended_exempt=10, special_plan=5,
        tuition_per_year=16000, scholarship_per_year=6000,
        dorm_available=False, dorm_per_year=0, years=3,
        accepts_equal_education=False, equal_education_extra="",
        cet4_required=True, cet6_required=False, graduation_years_required=0,
        accepts_cross_major=True, cross_major_note="接受跨考，复试需加试编程基础",
        source_level="研招网", source_note="研招网硕士专业目录（演示整理）",
        fetched_at=FETCHED,
    ),
    dict(
        university="Z大学", major="计算机科学与技术", year=2025,
        enrollment_total=40, recommended_exempt=25, special_plan=5,
        tuition_per_year=8000, scholarship_per_year=10000,
        dorm_available=True, dorm_per_year=1000, years=3,
        accepts_equal_education=True, equal_education_extra="加试两门专业基础课",
        cet4_required=False, cet6_required=True, graduation_years_required=0,
        accepts_cross_major=False, cross_major_note="仅接收计算机类相关专业",
        source_level="官方公示", source_note="2025 年招生专业目录（演示整理）",
        fetched_at=FETCHED,
    ),
]

CHANGES = [
    dict(university="W大学", major="计算机技术", effective_year=2026, kind="shrink",
         title="2026 年拟招 45 人，较去年减少 15 人",
         plain_text="2026 年计算机技术拟招 45 人（2025 年为 60 人），统考名额同步收紧，"
                    "报考前请按最新目录复核。",
         source_level="官方公示", published_at=date(2026, 9, 15), fetched_at=FETCHED),
    dict(university="W大学", major="计算机技术", effective_year=2026, kind="tuition",
         title="学费由 8000 元/年调整为 10000 元/年",
         plain_text="学费每年上涨 2000 元，按三年学制估算总支出增加约 6000 元。",
         source_level="官方公示", published_at=date(2026, 9, 15), fetched_at=FETCHED),
    dict(university="W大学", major="计算机技术", effective_year=2026, kind="subject",
         title="专业课由 408 统考调整为自命题 801",
         plain_text="专业课改考自命题 801（数据结构 + 操作系统），跨考生需要重新准备，"
                    "往年 408 复习资料不再完全适用。",
         source_level="官方公示", published_at=date(2026, 9, 15), fetched_at=FETCHED),
    dict(university="Y大学", major="软件工程", effective_year=2026, kind="dorm",
         title="2026 级专硕不提供宿舍",
         plain_text="2026 级专业硕士不提供宿舍，按三年估算需自行承担校外租房成本，"
                    "计算读研成本时请把租金算进去。",
         source_level="研招网", published_at=date(2026, 9, 20), fetched_at=FETCHED),
    dict(university="Z大学", major="计算机科学与技术", effective_year=2026, kind="cancel",
         title="2026 年招生目录暂未列入，存在停招风险",
         plain_text="2026 年招生目录暂未列入计算机科学与技术（学硕），可能停招或合并到其他专业，"
                    "建议同时准备 Plan B。",
         source_level="研招网", published_at=date(2026, 9, 10), fetched_at=FETCHED),
    dict(university="Z大学", major="计算机科学与技术", effective_year=2025, kind="shrink",
         title="推免占 25 人，统考实际名额仅 10 人",
         plain_text="2025 年总计划 40 人，其中推免 25 人、专项 5 人，统考实际可考名额只有 10 人，"
                    "看起来招 40 人并不等于统考招 40 人。",
         source_level="官方公示", published_at=date(2025, 9, 10), fetched_at=FETCHED),
]

OUTCOMES = [
    ("W大学", "计算机技术", 334, "上岸"), ("W大学", "计算机技术", 331, "上岸"),
    ("W大学", "计算机技术", 329, "上岸"), ("W大学", "计算机技术", 326, "上岸"),
    ("W大学", "计算机技术", 325, "上岸"), ("W大学", "计算机技术", 330, "调剂"),
    ("W大学", "计算机技术", 327, "调剂"), ("W大学", "计算机技术", 335, "调剂"),
    ("W大学", "计算机技术", 328, "二战"),
    ("Y大学", "软件工程", 348, "上岸"), ("Y大学", "软件工程", 344, "上岸"),
    ("Y大学", "软件工程", 341, "上岸"), ("Y大学", "软件工程", 346, "调剂"),
    ("Y大学", "软件工程", 342, "调剂"),
    ("Z大学", "计算机科学与技术", 358, "上岸"), ("Z大学", "计算机科学与技术", 355, "上岸"),
    ("Z大学", "计算机科学与技术", 352, "调剂"), ("Z大学", "计算机科学与技术", 350, "二战"),
]


class Command(BaseCommand):
    help = "导入择校情报演示数据（幂等）"

    def handle(self, *args, **options):
        for row in PROGRAMS:
            ProgramFact.objects.update_or_create(
                university=row["university"], major=row["major"], year=row["year"],
                defaults=row)
        for row in CHANGES:
            ChangeEvent.objects.update_or_create(
                university=row["university"], major=row["major"],
                title=row["title"], defaults=row)
        for university, major, score, outcome in OUTCOMES:
            ScoreOutcome.objects.get_or_create(
                university=university, major=major, year=2025,
                score=score, outcome=outcome,
                defaults={"source_level": "演示数据", "note": "演示样本"})
        self.stdout.write("择校情报演示数据已就绪：%d 个专业、%d 条变更、%d 条同分去向样本"
                          % (len(PROGRAMS), len(CHANGES), len(OUTCOMES)))
