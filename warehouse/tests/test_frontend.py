from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase, override_settings
from django.urls import include, path


# Mount the production frontend alongside the usual SQLite evaluator URLs.
urlpatterns = [
    path("", include("warehouse_api.urls")),
    path("", include("warehouse_api.frontend")),
]


@override_settings(ROOT_URLCONF=__name__, RENDER_GIT_COMMIT="a" * 40)
class ProductionFrontendTests(SimpleTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(override_settings(BASE_DIR=Path(directory.name)))
        dist = Path(directory.name) / "dist"
        (dist / "assets").mkdir(parents=True)
        (dist / "images").mkdir()
        for name, content in {
            "index.html": b"<html>Warehouse</html>",
            "ui-commit.txt": b"b" * 40 + b"\n",
            "assets/index-Abc_12-3.js": b"window.warehouse = true;",
            "assets/index-Abc_12-3.css": b"html {color: navy}",
            "images/warehouse-aisle.png": b"image fixture",
        }.items():
            (dist / name).write_bytes(content)

    def test_app_routes_use_the_uncached_html_and_report_release(self):
        for route in ("/", "/login", "/warehouse", "/shuttle", "/dashboard", "/users"):
            with self.subTest(route=route):
                with closing(self.client.get(route)) as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.headers["Content-Type"], "text/html; charset=utf-8")
                    self.assertIn("no-store", response.headers["Cache-Control"])
                    self.assertEqual(response.headers["X-Warehouse-UI-Commit"], "b" * 40)
                    self.assertEqual(response.headers["X-Warehouse-API-Commit"], "a" * 40)
                    self.assertEqual(b"".join(response.streaming_content), b"<html>Warehouse</html>")

    def test_assets_have_specific_types_and_cache_policy(self):
        for route, content_type, cache_control in (
            ("/assets/index-Abc_12-3.js", "javascript", "max-age=31536000, immutable"),
            ("/assets/index-Abc_12-3.css", "text/css", "max-age=31536000, immutable"),
            ("/images/warehouse-aisle.png", "image/png", "max-age=3600"),
        ):
            with self.subTest(route=route):
                with closing(self.client.head(route)) as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(content_type, response.headers["Content-Type"])
                    self.assertIn(cache_control, response.headers["Cache-Control"])

    def test_requests_for_other_paths_do_not_get_the_spa(self):
        for route in (
            "/does-not-exist", "/api/does-not-exist/", "/api/login", "/assets/missing-Abc_12-3.css",
            "/images/missing.png", "/assets/../ui-commit.txt", "/ui-commit.txt", "/.env.local",
        ):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(route).status_code, 404)
        self.assertEqual(self.client.post("/login").status_code, 405)
        response = self.client.get("/api/warehouse/map/")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.headers["Content-Type"], "application/json")
