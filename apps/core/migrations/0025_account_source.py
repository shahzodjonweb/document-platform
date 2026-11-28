from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0024_bot_conversation_keyboard'),
    ]

    operations = [
        migrations.AddField(
            model_name='account',
            name='source',
            field=models.CharField(blank=True, db_default='', default='', max_length=40),
        ),
    ]
