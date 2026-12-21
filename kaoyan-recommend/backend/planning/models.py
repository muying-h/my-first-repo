"""择校情报：资格体检、统考名额、读研成本、同分去向与简章变更。

设计边界：
- 全部是本地演示数据，来源等级显式标注（官方公示 / 研招网 / 用户上传已核验 / 推测 / 演示数据）；
- 只做“信息整理与规则自查”，不承诺录取，也不进入 AI 评估的检索与判定链路；
- 与实验1—10 的既有模型解耦：不改 University / Major / Admission / AdvisorTask。
"""
from django.db import models


class ProgramFact(models.Model):
    """一个院校-专业-年份的招生事实与规则，用于三个计算器与资格体检。"""

    SOURCE_CHOICES = [
        ("官方公示", "官方公示"),
        ("研招网", "研招网"),
        ("用户上传已核验", "用户上传已核验"),
        ("推测", "推测"),
        ("演示数据", "演示数据"),
    ]

    university = models.CharField(max_length=100, verbose_name="院校")
    major = models.CharField(max_length=100, verbose_name="专业")
    year = models.IntegerField(default=2025, verbose_name="年份")

    # 统考名额：总计划 - 推免 - 专项 = 真实统考名额
    enrollment_total = models.IntegerField(default=0, verbose_name="总计划")
    recommended_exempt = models.IntegerField(default=0, verbose_name="推免人数")
    special_plan = models.IntegerField(default=0, verbose_name="专项计划人数")

    # 读研成本（元）
    tuition_per_year = models.IntegerField(default=0, verbose_name="学费/年")
    scholarship_per_year = models.IntegerField(default=0, verbose_name="奖助/年")
    dorm_available = models.BooleanField(default=True, verbose_name="是否提供宿舍")
    dorm_per_year = models.IntegerField(default=0, verbose_name="住宿费/年")
    years = models.IntegerField(default=3, verbose_name="学制")

    # 报考资格规则
    accepts_equal_education = models.BooleanField(default=True, verbose_name="接受同等学力/专科")
    equal_education_extra = models.CharField(max_length=200, blank=True,
                                             verbose_name="同等学力加试说明")
    cet4_required = models.BooleanField(default=False, verbose_name="要求四级")
    cet6_required = models.BooleanField(default=False, verbose_name="要求六级")
    graduation_years_required = models.IntegerField(default=0,
                                                    verbose_name="同等学力/专科毕业年限要求")
    accepts_cross_major = models.BooleanField(default=True, verbose_name="接受跨考")
    cross_major_note = models.CharField(max_length=200, blank=True, verbose_name="跨考说明")

    # 可信度分层
    source_level = models.CharField(max_length=20, choices=SOURCE_CHOICES,
                                    default="演示数据", verbose_name="来源等级")
    source_note = models.CharField(max_length=200, blank=True, verbose_name="来源说明")
    fetched_at = models.DateField(null=True, blank=True, verbose_name="抓取日期")

    class Meta:
        unique_together = ("university", "major", "year")
        ordering = ["university", "major", "-year"]

    def __str__(self):
        return "%s-%s-%s" % (self.university, self.major, self.year)


class ChangeEvent(models.Model):
    """招生简章变更：把“缩招/改科目/涨学费/不提供宿舍/专业撤销”写成人话。"""

    KIND_CHOICES = [
        ("shrink", "缩招"),
        ("subject", "改科目"),
        ("tuition", "涨学费"),
        ("dorm", "不提供宿舍"),
        ("cancel", "专业撤销/停招"),
        ("other", "其他"),
    ]

    university = models.CharField(max_length=100, verbose_name="院校")
    major = models.CharField(max_length=100, blank=True, verbose_name="专业")
    effective_year = models.IntegerField(default=2026, verbose_name="生效年份")
    kind = models.CharField(max_length=12, choices=KIND_CHOICES, verbose_name="变更类型")
    title = models.CharField(max_length=120, verbose_name="标题")
    plain_text = models.CharField(max_length=400, verbose_name="人话解释")
    source_level = models.CharField(max_length=20, choices=ProgramFact.SOURCE_CHOICES,
                                    default="演示数据", verbose_name="来源等级")
    published_at = models.DateField(null=True, blank=True, verbose_name="发布日期")
    fetched_at = models.DateField(null=True, blank=True, verbose_name="抓取日期")

    class Meta:
        ordering = ["-published_at", "-id"]

    def __str__(self):
        return "%s-%s" % (self.university, self.title)


class ScoreOutcome(models.Model):
    """同分去向样本：某校某专业某分数段的考生最终去向（演示数据，用于同分去向图）。"""

    OUTCOME_CHOICES = [
        ("上岸", "上岸"),
        ("调剂", "调剂"),
        ("二战", "二战"),
    ]

    university = models.CharField(max_length=100, verbose_name="院校")
    major = models.CharField(max_length=100, verbose_name="专业")
    year = models.IntegerField(default=2025, verbose_name="年份")
    score = models.IntegerField(verbose_name="初试分数")
    outcome = models.CharField(max_length=10, choices=OUTCOME_CHOICES, verbose_name="最终去向")
    note = models.CharField(max_length=200, blank=True, verbose_name="备注")
    source_level = models.CharField(max_length=20, choices=ProgramFact.SOURCE_CHOICES,
                                    default="演示数据", verbose_name="来源等级")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-score", "-id"]

    def __str__(self):
        return "%s-%s-%s-%s" % (self.university, self.major, self.score, self.outcome)
