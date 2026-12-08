from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('studio', '0013_editor_task_action'),
    ]

    operations = [
        migrations.AddField(
            model_name='providerattempt',
            name='web_searches',
            field=models.PositiveIntegerField(null=True),
        ),
    ]
