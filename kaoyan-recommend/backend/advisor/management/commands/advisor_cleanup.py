"""清理过期任务：python manage.py advisor_cleanup --days 7"""
from django.core.management.base import BaseCommand

from advisor.services import cleanup


class Command(BaseCommand):
    help = "删除超过保留期的已结束报考评估任务（默认 7 天）"

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=None,
                            help="保留天数，默认取 settings.ADVISOR_RETENTION_DAYS")

    def handle(self, *args, **options):
        count = cleanup(options["days"])
        self.stdout.write(self.style.SUCCESS("已清理 %d 条过期任务" % count))
