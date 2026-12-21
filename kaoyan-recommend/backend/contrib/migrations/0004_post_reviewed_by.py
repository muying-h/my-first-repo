"""审核留痕：记录审核人（管理员登录名）。"""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("contrib", "0003_forum_coin"),
        ("authtoken", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="post", name="reviewed_by",
            field=models.CharField(blank=True, default="", max_length=64,
                                   verbose_name="审核人"),
        ),
    ]
