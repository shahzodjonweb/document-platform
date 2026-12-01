from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0026_service_rating'),
    ]

    operations = [
        migrations.AddField(
            model_name='post',
            name='in_menu',
            field=models.BooleanField(db_default=False, default=False),
        ),
        migrations.AddConstraint(
            model_name='post',
            constraint=models.UniqueConstraint(condition=models.Q(('in_menu', True)), fields=('in_menu',), name='one_menu_post'),
        ),
    ]
