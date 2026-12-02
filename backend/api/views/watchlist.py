"""
The logged-in user's watchlist.

- GET    /watchlist/                 the user's securities with prices, in the order added.
                                     Delisted securities stay in the database but aren't shown.
                                     The client polls this every 5 seconds for fresh prices.
                                     Paginated: ?page=2&page_size=20 (default 50, max 100);
                                     returns {count, next, previous, results}.
                                     Sorted: ?sort_by=name|price|ticker&sort_order=asc|desc.
                                     Without sort_by, the order added (sort_order still applies).
                                     Name sorts ignore case; no-price stocks go last on price.
- POST   /watchlist/                 add {"security_id": 12}. 201 when added; 200 with the
                                     existing item if it was already there; 404 for an unknown
                                     or delisted security.
- DELETE /watchlist/<security_id>/   remove. 204, or 404 if it isn't on the watchlist.

Which securities a user watches comes from the Redis watchlist cache (`db.watchlist_cache`,
1 hour; cleared on add and remove), and their prices from the Redis price cache
(`db.price_cache`, kept fresh by the worker). Both fall back to the database on a miss. Never
from the stock API.
"""
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from api.serializers import WatchlistAddSerializer, WatchlistItemSerializer
from db import price_cache, watchlist_cache
from db.models import Security, WatchlistItem

NOT_FOUND = {'detail': 'Security not found.'}
NOT_ON_WATCHLIST = {'detail': 'Security is not on your watchlist.'}

# sort_by value -> sort key for a WatchlistItem. Ties fall back to ticker, then exchange.
SORT_KEYS = {
    'name': lambda item: (item.security.name.casefold(), item.security.ticker, item.security.exchange),
    'ticker': lambda item: (item.security.ticker, item.security.exchange),
    'price': lambda item: (item.security.last_price, item.security.ticker, item.security.exchange),
}
SORT_ORDERS = ('asc', 'desc')


class WatchlistPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 100


class WatchlistView(APIView):
    def get(self, request):
        sort_by = request.query_params.get('sort_by')
        sort_order = request.query_params.get('sort_order', 'asc')
        errors = {}
        if sort_by is not None and sort_by not in SORT_KEYS:
            errors['sort_by'] = [f'Must be one of: {", ".join(SORT_KEYS)}.']
        if sort_order not in SORT_ORDERS:
            errors['sort_order'] = [f'Must be one of: {", ".join(SORT_ORDERS)}.']
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)

        # Which securities: cache first. Their prices (and active flag): cache first, one read.
        items = watchlist_cache.get_items(request.user.pk)
        securities = price_cache.get_securities((exchange, ticker) for exchange, ticker, _ in items)

        shown = []
        for exchange, ticker, created_at in items:
            security = securities.get((exchange, ticker))
            if security is not None and security.is_active:  # delisted: kept, not shown
                shown.append(WatchlistItem(security=security, created_at=created_at))
        shown = _sort(shown, sort_by, descending=sort_order == 'desc')

        # Sort and paginate after hiding delisted items, so counts and page sizes match what's shown.
        # A watchlist can't hold more than every listed security (~100), so reading all
        # their prices first is one small MGET.
        paginator = WatchlistPagination()
        page = paginator.paginate_queryset(shown, request, view=self)
        return paginator.get_paginated_response(WatchlistItemSerializer(page, many=True).data)

    def post(self, request):
        serializer = WatchlistAddSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        security = Security.objects.filter(pk=serializer.validated_data['security_id'], is_active=True).first()
        if security is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)

        # The unique (user, security) constraint makes this safe against concurrent adds.
        item, created = WatchlistItem.objects.get_or_create(user=request.user, security=security)
        if created:
            watchlist_cache.clear(request.user.pk)
        return Response(WatchlistItemSerializer(item).data,
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


def _sort(items, sort_by, descending):
    """Sort in memory (the whole list is already loaded). Items with no price stay last."""
    if sort_by is None:
        return list(reversed(items)) if descending else items  # already in the order added
    key = SORT_KEYS[sort_by]
    if sort_by == 'price':
        priced = [i for i in items if i.security.last_price is not None]
        unpriced = [i for i in items if i.security.last_price is None]
        return sorted(priced, key=key, reverse=descending) + sorted(unpriced, key=SORT_KEYS['ticker'])
    return sorted(items, key=key, reverse=descending)


class WatchlistItemView(APIView):
    def delete(self, request, security_id):
        deleted, _ = WatchlistItem.objects.filter(user=request.user, security_id=security_id).delete()
        if not deleted:
            return Response(NOT_ON_WATCHLIST, status=status.HTTP_404_NOT_FOUND)
        watchlist_cache.clear(request.user.pk)
        return Response(status=status.HTTP_204_NO_CONTENT)
