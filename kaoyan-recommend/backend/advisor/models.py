"""实验8 集成层任务模型。

实验7 的 advise_v10() 只是一个函数，调用方必须同步等待；
接入软件后，界面需要知道“任务排队/处理中/成功/失败/取消”，
刷新后还要能恢复，因此把一次评估落成一条 AdvisorTask 记录。

数据最小化：只保存完成本次评估所必需的用户输入与输出；
不采集账号、手机号等身份信息（项目本身无账号体系）。
"""
from django.db import models


class AdvisorTask(models.Model):
    STATUS_WAITING = "waiting"
    STATUS_PROCESSING = "processing"
    STATUS_SUCCESS = "success"
    STATUS_FAILED = "failed"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_WAITING, "等待"),
        (STATUS_PROCESSING, "处理中"),
        (STATUS_SUCCESS, "成功"),
        (STATUS_FAILED, "失败"),
        (STATUS_CANCELLED, "取消"),
    ]

    task_no = models.CharField(max_length=32, unique=True, verbose_name="任务编号")
    client_token = models.CharField(max_length=64, unique=True, null=True,
                                    blank=True, verbose_name="客户端幂等令牌")
    # 匿名访客标识：由浏览器首次访问时生成并保存在 localStorage，
    # 只用于“我的评估记录”归属，不含任何身份信息。
    visitor_id = models.CharField(max_length=64, blank=True, default="",
                                  db_index=True, verbose_name="匿名访客标识")
    parent_task_no = models.CharField(max_length=32, blank=True,
                                      verbose_name="来源任务编号")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES,
                              default=STATUS_WAITING, verbose_name="任务状态")

    university = models.CharField(max_length=100, verbose_name="目标院校")
    major = models.CharField(max_length=100, verbose_name="目标专业")
    score = models.IntegerField(verbose_name="初试预估分")
    background = models.CharField(max_length=200, blank=True, verbose_name="本科背景")
    region = models.CharField(max_length=50, blank=True, verbose_name="意向地区")
    input_json = models.JSONField(default=dict, verbose_name="输入快照")

    result_json = models.JSONField(null=True, blank=True, verbose_name="AI结果")
    # 实验10：记录本次任务触发的安全处理（脱敏命中、注入拦截、输出清洗），
    # 只存规则名与计数，不存被脱敏的原文。
    security_json = models.JSONField(default=dict, blank=True,
                                     verbose_name="安全防护记录")
    edited_json = models.JSONField(null=True, blank=True, verbose_name="人工修改稿")
    model_name = models.CharField(max_length=64, blank=True, verbose_name="模型")
    attempts = models.IntegerField(default=0, verbose_name="模型调用次数")
    elapsed_seconds = models.FloatField(null=True, blank=True, verbose_name="耗时秒")

    degraded = models.BooleanField(default=False, verbose_name="是否降级")
    error_code = models.CharField(max_length=40, blank=True, verbose_name="错误码")
    error_message = models.CharField(max_length=300, blank=True, verbose_name="错误说明")

    cancel_requested = models.BooleanField(default=False, verbose_name="已请求取消")
    late_discarded = models.BooleanField(default=False, verbose_name="迟到结果已丢弃")
    handoff = models.BooleanField(default=False, verbose_name="转人工")
    handoff_note = models.TextField(blank=True, verbose_name="转人工备注")
    handoff_at = models.DateTimeField(null=True, blank=True, verbose_name="转人工时间")
    abandoned = models.BooleanField(default=False, verbose_name="用户放弃结果")
    abandoned_at = models.DateTimeField(null=True, blank=True, verbose_name="放弃时间")
    saved_at = models.DateTimeField(null=True, blank=True, verbose_name="人工保存时间")
    simulate = models.CharField(max_length=16, blank=True, verbose_name="故障模拟")

    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "updated_at"])]

    def __str__(self):
        return "%s(%s)" % (self.task_no, self.status)
