"""论坛化扩展：分类字段、获币数、投币记录（每访客每帖唯一）。"""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("contrib", "0002_seed")]

    operations = [
        migrations.AddField(
            model_name="post", name="category",
            field=models.CharField(choices=[("experience", "上岸经验"),
                                            ("interview", "复试内容"),
                                            ("material", "资料共享")],
                                   default="experience", max_length=12,
                                   verbose_name="分类"),
        ),
        migrations.AddField(
            model_name="post", name="coins",
            field=models.IntegerField(default=0, verbose_name="获币数"),
        ),
        migrations.CreateModel(
            name="Coin",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True,
                                           serialize=False, verbose_name="ID")),
                ("visitor_id", models.CharField(max_length=64, verbose_name="访客标识")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("post", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                           related_name="coin_records",
                                           to="contrib.post", verbose_name="投稿")),
            ],
            options={"ordering": ["-created_at"],
                     "unique_together": {("post", "visitor_id")}},
        ),
    ]
