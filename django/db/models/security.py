"""
Security model: a single stock market security (stock or ETF).

We have added the initial Security model for you with common fields for a
stock market security. Add any additional fields you need to this model to
complete the case study.
"""

from django.db import models


class Security(models.Model):
    """
    Represents a Stock or ETF trading in the US stock market, i.e. Apple,
    Google, SPDR S&P 500 ETF Trust, etc.
    """

    # The security’s name (e.g. Netflix Inc)
    name = models.TextField(null=False, blank=False)

    # The security’s ticker (e.g. NFLX)
    ticker = models.TextField(null=False, blank=False)

    # This field is used to store the last price of a security
    last_price = models.DecimalField(
        null=True, blank=True, decimal_places=2, max_digits=11,
    )

    # TODO: Add additional fields here.
    # ex: description, exchange name, etc.
