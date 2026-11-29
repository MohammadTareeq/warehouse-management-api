import re

from django.conf import settings
from django.http import FileResponse, Http404
from django.urls import path, re_path
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe


def open_frontend_file(relative_path):
    try:
        return (settings.BASE_DIR / "dist" / relative_path).open("rb")
    except FileNotFoundError:
        raise Http404 from None


@never_cache
@require_safe
def app_shell(request):
    response = FileResponse(open_frontend_file("index.html"), content_type="text/html; charset=utf-8")
    try:
        with open_frontend_file("ui-commit.txt") as release:
            ui_commit = release.read(41).decode("ascii", errors="ignore").strip()
    except Http404:
        ui_commit = ""
    for header, commit in (
        ("X-Warehouse-UI-Commit", ui_commit),
        ("X-Warehouse-API-Commit", settings.RENDER_GIT_COMMIT),
    ):
        if re.fullmatch(r"[0-9a-f]{40}", commit):
            response[header] = commit
    return response


@require_safe
def built_asset(request, filename):
    response = FileResponse(open_frontend_file(f"assets/{filename}"))
    response["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


@require_safe
def login_image(request):
    response = FileResponse(open_frontend_file("images/warehouse-aisle.png"), content_type="image/png")
    response["Cache-Control"] = "public, max-age=3600"
    return response


urlpatterns = [
    re_path(r"\A(?:login/?|warehouse/?|shuttle/?|dashboard/?|users/?)?\Z", app_shell),
    re_path(r"\Aassets/(?P<filename>[A-Za-z0-9_.-]+-[A-Za-z0-9_-]{8}\.[A-Za-z0-9]+)\Z", built_asset),
    path("images/warehouse-aisle.png", login_image),
]
