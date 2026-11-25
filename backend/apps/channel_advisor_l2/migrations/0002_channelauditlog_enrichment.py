from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("channel_advisor_l2", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="channelauditlog",
            name="user",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="channel_audits",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="channelauditlog",
            name="channel_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="channelauditlog",
            name="channel_title",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="channelauditlog",
            name="subscriber_count",
            field=models.BigIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="channelauditlog",
            name="video_count",
            field=models.BigIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="channelauditlog",
            name="view_count",
            field=models.BigIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="channelauditlog",
            name="extracted_keywords",
            field=models.JSONField(
                blank=True,
                default=list,
                help_text="Danh sách từ khóa TF-IDF trích xuất từ tiêu đề & tags các video gần nhất",
            ),
        ),
        migrations.AddField(
            model_name="channelauditlog",
            name="recommended_niches",
            field=models.JSONField(
                blank=True,
                default=list,
                help_text="Top ngách chủ đề thịnh hành khớp với nội dung kênh",
            ),
        ),
        migrations.AddField(
            model_name="channelauditlog",
            name="analysis_summary",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text="Chỉ số tương tác trung bình, tần suất đăng bài và đánh giá tổng quan",
            ),
        ),
        migrations.AddField(
            model_name="channelauditlog",
            name="data_source",
            field=models.CharField(
                choices=[
                    ("YOUTUBE_API_V3", "YouTube Data API v3"),
                    ("SIMULATED_FALLBACK", "Chế độ Mô phỏng Dự phòng"),
                    ("REDIS_CACHE", "Bộ nhớ đệm Redis"),
                ],
                default="YOUTUBE_API_V3",
                max_length=32,
            ),
        ),
        migrations.AddField(
            model_name="channelauditlog",
            name="execution_duration_ms",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddIndex(
            model_name="channelauditlog",
            index=models.Index(fields=["user", "-created_at"], name="idx_audit_user_created"),
        ),
        migrations.AddIndex(
            model_name="channelauditlog",
            index=models.Index(fields=["channel_id"], name="idx_audit_channel_id"),
        ),
    ]