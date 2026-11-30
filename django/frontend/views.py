from django.conf import settings
from django.http import FileResponse, HttpResponse
from django.views.decorators.http import require_GET


@require_GET
def index(request):
    """
    Serve the React app's entry point.
    """
    index_file = settings.FRONTEND_DIST_DIR / 'index.html'
    if not index_file.is_file():
        return HttpResponse(
            'Frontend build not found. Run `make up` (or `make build-client`) to build it.',
            status=503,
            content_type='text/plain',
        )
    return FileResponse(index_file.open('rb'), content_type='text/html')
