import django.contrib.postgres.indexes
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("reports_l1", "0001_initial"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="trendreport",
            index=models.Index(fields=["user", "-created_at"], name="idx_report_user_created"),
        ),
        migrations.AddIndex(
            model_name="trendreport",
            index=models.Index(fields=["user", "status"], name="idx_report_user_status"),
        ),
        migrations.AddIndex(
            model_name="marketresearchitem",
            index=models.Index(
                fields=["report", "status", "-created_at"],
                name="idx_mri_report_status_created",
            ),
        ),
        migrations.AddIndex(
            model_name="marketresearchitem",
            index=models.Index(
                fields=["topic_name", "target_date", "model_type"],
                name="idx_mri_topic_date_model",
            ),
        ),
        migrations.AddIndex(
            model_name="marketresearchitem",
            index=django.contrib.postgres.indexes.GinIndex(
                fields=["forecast_result"],
                opclasses=["jsonb_path_ops"],
                name="idx_mri_forecast_gin",
            ),
        ),
    ]