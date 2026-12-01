import uuid

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0025_account_source'),
    ]

    operations = [
        migrations.CreateModel(
            name='ServiceRating',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('service', models.CharField(max_length=100)),
                ('category', models.CharField(blank=True, default='', max_length=100)),
                ('channel', models.CharField(max_length=16)),
                ('asked_at', models.DateTimeField(blank=True, null=True)),
                ('prompt_status', models.CharField(blank=True, default='', max_length=16)),
                ('message_id', models.BigIntegerField(blank=True, null=True)),
                ('stars', models.PositiveSmallIntegerField(blank=True, null=True)),
                ('comment', models.TextField(blank=True, default='')),
                ('rated_at', models.DateTimeField(blank=True, null=True)),
                ('rated_via', models.CharField(blank=True, default='', max_length=16)),
                ('dismissed_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('account', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='ratings', to='core.account')),
                ('job', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='rating', to='core.job')),
            ],
            options={
                'indexes': [models.Index(fields=['account', 'service', 'asked_at'], name='rating_asked'),
                            models.Index(fields=['service', 'rated_at'], name='rating_service'),
                            models.Index(fields=['rated_at'], name='rating_rated')],
                'constraints': [models.CheckConstraint(condition=models.Q(('stars__isnull', True), models.Q(('stars__gte', 1), ('stars__lte', 5)), _connector='OR'), name='rating_stars_1_to_5')],
            },
        ),
    ]
