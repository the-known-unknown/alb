"""
Security search.

- GET /securities/?q=app   active securities whose ticker or name contains `q` (any case),
                           sorted by ticker, at most SEARCH_LIMIT. Each says whether it's on
                           the user's watchlist. An empty `q` returns [].

A plain "contains" query, no search index: fine for today's ~100 securities (a full scan is
well under a millisecond).
"""
from django.db.models import Q
from rest_framework.response import Response
from rest_framework.views import APIView

from api.serializers import SecuritySerializer
from db.models import Security

SEARCH_LIMIT = 20


class SecuritySearchView(APIView):
    def get(self, request):
        q = request.query_params.get('q', '').strip()
        if not q:
            return Response([])

        results = list(
            Security.objects.filter(Q(ticker__icontains=q) | Q(name__icontains=q), is_active=True)
            .order_by('ticker', 'exchange')[:SEARCH_LIMIT]
        )
        watched_ids = set(
            request.user.watchlist_items.filter(security__in=results).values_list('security_id', flat=True)
        )
        return Response(SecuritySerializer(results, many=True, context={'watched_ids': watched_ids}).data)
