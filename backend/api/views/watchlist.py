"""
The logged-in user's watchlist.

- GET    /watchlist/                 the user's securities with prices, in the order added.
                                     Delisted securities stay in the database but aren't shown.
                                     The client polls this every 5 seconds for fresh prices.
- POST   /watchlist/                 add {"security_id": 12}. 201 when added; 200 with the
                                     existing item if it was already there; 404 for an unknown
                                     or delisted security.
- DELETE /watchlist/<security_id>/   remove. 204, or 404 if it isn't on the watchlist.

Prices come from the database (kept fresh by the worker), never from the stock API.
"""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from api.serializers import WatchlistAddSerializer, WatchlistItemSerializer
from db.models import Security, WatchlistItem

NOT_FOUND = {'detail': 'Security not found.'}
NOT_ON_WATCHLIST = {'detail': 'Security is not on your watchlist.'}


class WatchlistView(APIView):
    def get(self, request):
        items = (
            WatchlistItem.objects.filter(user=request.user, security__is_active=True)
            .select_related('security')
            .order_by('created_at', 'id')
        )
        return Response(WatchlistItemSerializer(items, many=True).data)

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
