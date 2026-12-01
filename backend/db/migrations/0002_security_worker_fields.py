"""
Prepare Security for the background worker: an exchange column, (exchange, ticker) unique
together (the upsert key), 4-decimal prices, is_active for delisted tickers, and
created_at / updated_at timestamps.

Rows that already exist (if any) get the migration time for both timestamps.
"""
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('db', '0001_initial'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='security',
            options={'ordering': ['exchange', 'ticker'], 'verbose_name_plural': 'securities'},
        ),
        migrations.AlterField(
            model_name='security',
            name='last_price',
            field=models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name='security',
            name='exchange',
            field=models.TextField(default='casestudy'),
        ),
        migrations.AddField(
            model_name='security',
            name='is_active',
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name='security',
            name='created_at',
            field=models.DateTimeField(auto_now_add=True, default=django.utils.timezone.now),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='security',
            name='updated_at',
            field=models.DateTimeField(auto_now=True),
        ),
        migrations.AddConstraint(
            model_name='security',
            constraint=models.UniqueConstraint(
                fields=('exchange', 'ticker'), name='security_unique_exchange_ticker',
            ),
        ),
        migrations.AddIndex(
            model_name='security',
            index=models.Index(fields=['ticker'], name='security_ticker_idx'),
        ),
    ]
