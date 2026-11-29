from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from warehouse_api.database import database_settings, hosted_postgres_settings, production_database_settings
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

    def test_production_requires_postgresql_and_rejects_sqlite_override(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "Set DATABASE_URL and DATABASE_URL_UNPOOLED"):
            database_settings(Path("unused"), {}, production=True)
        with self.assertRaisesMessage(ImproperlyConfigured, "Remove SQLITE_PATH"):
            database_settings(Path("unused"), {"SQLITE_PATH": "misconfigured.sqlite3"}, production=True)

    def test_production_uses_direct_connection_only_for_migrations(self):
        direct = {"NAME": "warehouse_demo", "HOST": "ep-warehouse.example.neon.tech", "PORT": ""}
        pooled = {**direct, "HOST": "ep-warehouse-pooler.example.neon.tech"}
        urls = {"DATABASE_URL": "pooled", "DATABASE_URL_UNPOOLED": "direct"}
        with patch("warehouse_api.database.hosted_postgres_settings", side_effect=[pooled, direct, pooled, direct]):
            self.assertIs(production_database_settings(urls), pooled)
            self.assertIs(production_database_settings(urls | {"WAREHOUSE_MIGRATION_CONNECTION": "1"}), direct)

        with patch("warehouse_api.database.hosted_postgres_settings", side_effect=[pooled, {**direct, "NAME": "other"}]):
            with self.assertRaisesMessage(ImproperlyConfigured, "must point to the same Neon database"):
                production_database_settings(urls)
