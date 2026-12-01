"""
The logged-in user's watchlist.

- GET    /watchlist/                 the user's securities with prices, in the order added.
                                     Delisted securities stay in the database but aren't shown.
                                     The client polls this every 5 seconds for fresh prices.
- POST   /watchlist/                 add {"security_id": 12}. 201 when added; 200 with the
                                     existing item if it was already there; 404 for an unknown
                                     or delisted security.
- DELETE /watchlist/<security_id>/   remove. 204, or 404 if it isn't on the watchlist.

Prices come from the Redis price cache (`db.price_cache`), falling back to the database on a
miss; the worker keeps both fresh. Never from the stock API. The list of which securities a
user watches is read from the database.
"""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from api.serializers import WatchlistAddSerializer, WatchlistItemSerializer
from db import price_cache
from db.models import Security, WatchlistItem

NOT_FOUND = {'detail': 'Security not found.'}
NOT_ON_WATCHLIST = {'detail': 'Security is not on your watchlist.'}


class WatchlistView(APIView):
    def get(self, request):
        # Which securities, from the database (just ids and keys, no prices).
        items = list(
            WatchlistItem.objects.filter(user=request.user)
            .select_related('security')
            .only('id', 'created_at', 'security__id', 'security__exchange', 'security__ticker')
            .order_by('created_at', 'id')
        )
        # Their prices (and active flag), from the cache in one read.
        securities = price_cache.get_securities((i.security.exchange, i.security.ticker) for i in items)

        shown = []
        for item in items:
            security = securities.get((item.security.exchange, item.security.ticker))
            if security is not None and security.is_active:  # delisted: kept, not shown
                item.security = security
                shown.append(item)
        return Response(WatchlistItemSerializer(shown, many=True).data)

    def post(self, request):
        serializer = WatchlistAddSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        security = Security.objects.filter(pk=serializer.validated_data['security_id'], is_active=True).first()
        if security is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)

        # The unique (user, security) constraint makes this safe against concurrent adds.
        item, created = WatchlistItem.objects.get_or_create(user=request.user, security=security)
        return Response(WatchlistItemSerializer(item).data,
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class WatchlistItemView(APIView):
    def delete(self, request, security_id):
        deleted, _ = WatchlistItem.objects.filter(user=request.user, security_id=security_id).delete()
        if not deleted:
            return Response(NOT_ON_WATCHLIST, status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)
