from django.db import migrations, models


class Migration(migrations.Migration):
    """
    Price change now means "since the previous day's close": store previous_close and compute
    the change (Security.price_change property). The old stored price_change (move since the
    previous different price) is dropped, not renamed: its values aren't closes.
    """

    dependencies = [
        ('db', '0004_security_price_change'),
    ]

    operations = [
        migrations.AddField(
            model_name='security',
            name='previous_close',
            field=models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True),
        ),
        migrations.RemoveField(
            model_name='security',
            name='price_change',
        ),
    ]
