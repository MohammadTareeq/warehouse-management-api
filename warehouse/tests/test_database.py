from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from warehouse_api.database import database_settings, hosted_postgres_settings
from warehouse_api.test_runner import WarehouseTestRunner


class DatabaseConfigurationTests(SimpleTestCase):
    def test_sqlite_path_overrides_both_postgres_configurations(self):
        database = database_settings(Path("unused"), {
            "SQLITE_PATH": "isolated.sqlite3",
            "DATABASE_URL": "not-a-postgres-url",
            "POSTGRES_DB": "warehouse_demo",
        })
        self.assertEqual(database["ENGINE"], "django.db.backends.sqlite3")
        self.assertEqual(database["NAME"], "isolated.sqlite3")
        self.assertEqual(database["OPTIONS"]["transaction_mode"], "IMMEDIATE")

    def test_invalid_database_url_is_rejected_without_echoing_value(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "DATABASE_URL must be a PostgreSQL connection URL."):
            hosted_postgres_settings("not-a-postgres-url")

    def test_runner_refuses_demo_database_even_when_postgres_qa_flag_is_set(self):
        database = {"ENGINE": "django.db.backends.postgresql", "NAME": "warehouse_demo"}
        configuration = SimpleNamespace(DATABASES={"default": database})
        with patch("warehouse_api.test_runner.settings", configuration), patch.dict(
            "os.environ", {"WAREHOUSE_POSTGRES_QA": "1"}
        ), patch("django.test.runner.DiscoverRunner.run_tests") as run:
            with self.assertRaisesMessage(ImproperlyConfigured, "require an isolated warehouse_qa database"):
                WarehouseTestRunner().run_tests([])
            run.assert_not_called()
