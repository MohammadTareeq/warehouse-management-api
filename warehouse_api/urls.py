from django.conf import settings
from django.db import DatabaseError, connection
from django.urls import include, path
from django.views.decorators.cache import never_cache
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@never_cache
@api_view(["GET", "HEAD"])
@authentication_classes([])
@permission_classes([AllowAny])
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return Response({"status": "unavailable"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    return Response({"status": "ok"})


urlpatterns = [
    path("api/health/", health, name="health"),
    path("api/", include("warehouse.urls")),
]

if settings.PRODUCTION:
    urlpatterns += [path("", include("warehouse_api.frontend"))]
