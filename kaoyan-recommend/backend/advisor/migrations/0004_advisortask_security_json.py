from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("advisor", "0003_advisortask_visitor_id"),
    ]

    operations = [
        migrations.AddField(
            model_name="advisortask",
            name="security_json",
            field=models.JSONField(blank=True, default=dict,
                                   verbose_name="安全防护记录"),
        ),
    ]
