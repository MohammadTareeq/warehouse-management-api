import os

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test.runner import DiscoverRunner


class WarehouseTestRunner(DiscoverRunner):
    def run_tests(self, test_labels, **kwargs):
        database = settings.DATABASES["default"]
        if database["ENGINE"] == "django.db.backends.postgresql" and (
            os.environ.get("WAREHOUSE_POSTGRES_QA") != "1"
            or database["NAME"] != "warehouse_qa"
            or database.get("TEST", {}).get("NAME") not in (None, "test_warehouse_qa")
        ):
            raise ImproperlyConfigured(
                "PostgreSQL tests require an isolated warehouse_qa database and WAREHOUSE_POSTGRES_QA=1. "
                "Use SQLITE_PATH to run the normal evaluator tests."
            )
        return super().run_tests(test_labels, **kwargs)
