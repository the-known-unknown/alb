from decimal import ROUND_HALF_UP, Decimal

from django.contrib.auth.models import User
from rest_framework import serializers

from db.models import Security, WatchlistItem
from utils.exchanges import EXCHANGES

CENTS = Decimal('0.01')


class LoginSerializer(serializers.Serializer):
    # Accepts either a username or an email address.
    username = serializers.CharField(max_length=254, trim_whitespace=True)
    password = serializers.CharField(max_length=128, trim_whitespace=False)


class UserSerializer(serializers.ModelSerializer):
    """
    The logged-in user, as returned by /auth/login/ and /auth/me/.

    `is_staff` tells the client whether this is a staff user (can use the Django admin) or a
    normal user. It's for display only; the server still checks permissions on every request.
    """

    class Meta:
        model = User
        fields = ('id', 'username', 'email', 'first_name', 'last_name', 'is_staff')
        read_only_fields = fields


class MoneyField(serializers.Field):
    """
    A price as a string with 2 decimals ("352.16", "-1.25"), or null. Prices are stored with
    4 decimals; strings keep them exact for the client, which only has to display them.
    """

    def to_representation(self, value):
        return None if value is None else str(Decimal(value).quantize(CENTS, rounding=ROUND_HALF_UP))


class SecuritySerializer(serializers.ModelSerializer):
    """
    A security with its latest price and the exchange's currency.

    `price_change` is the change since the previous day's close (last_price - previous_close),
    computed from the stored 4-decimal prices, then rounded. Null if either price is null.
    `percent_change` is that change as a percentage of the previous close ("-0.36" means
    -0.36%), same 2-decimal format. Null when price_change is null or the previous close is 0.

    Pass `watched_ids` (a set of security ids) in the context to include `on_watchlist`.
    """

    last_price = MoneyField()
    previous_close = MoneyField()
    price_change = MoneyField()
    percent_change = MoneyField()  # same 2-decimal string format; a percentage, not money
    currency = serializers.SerializerMethodField()
    symbol = serializers.SerializerMethodField()

    class Meta:
        model = Security
        fields = ('id', 'ticker', 'name', 'exchange', 'currency', 'symbol',
                  'last_price', 'previous_close', 'price_change', 'percent_change')
        read_only_fields = fields

    def get_currency(self, security):
        exchange = EXCHANGES.get(security.exchange)
        return exchange.currency if exchange else None

    def get_symbol(self, security):
        exchange = EXCHANGES.get(security.exchange)
        return exchange.symbol if exchange else None

    def to_representation(self, security):
        data = super().to_representation(security)
        if 'watched_ids' in self.context:
            data['on_watchlist'] = security.pk in self.context['watched_ids']
        return data


class WatchlistItemSerializer(serializers.ModelSerializer):
    """A watchlist entry: the security (with price) and when it was added."""

    security = SecuritySerializer(read_only=True)

    class Meta:
        model = WatchlistItem
        fields = ('security', 'created_at')
        read_only_fields = fields


class WatchlistAddSerializer(serializers.Serializer):
    security_id = serializers.IntegerField(min_value=1)
