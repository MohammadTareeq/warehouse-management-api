import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from django.conf import settings
from django.db import IntegrityError, connections
from django.test import SimpleTestCase, TransactionTestCase

from warehouse.models import Location, Pallet, StockMovement
from warehouse.services import Conflict, load_pallet, unload_pallet


class StockTransactionTests(TransactionTestCase):
    def setUp(self):
        for code in ("A1", "B2", "C2"):
            Location.objects.get_or_create(code=code)

    def load(self, destination, number):
        return load_pallet(
            destination=destination, pallet_number=number, barcode="007", product_name="Synthetic box", quantity=1
        )

    def race(self, *operations):
        ready = Barrier(len(operations), timeout=10)

        def run(operation):
            try:
                ready.wait()
                operation()
                return "committed"
            except Conflict:
                return "conflict"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(operations)) as executor:
            tasks = [executor.submit(run, operation) for operation in operations]
            return [task.result(timeout=15) for task in tasks]

    def test_simultaneous_loads_for_the_same_cell_have_one_winner(self):
        outcomes = self.race(lambda: self.load("B2", "LEFT"), lambda: self.load("B2", "RIGHT"))
        self.assertCountEqual(outcomes, ["committed", "conflict"])
        pallet = Pallet.objects.get()
        self.assertEqual(StockMovement.objects.get().pallet_number, pallet.pallet_number)

    def test_simultaneous_loads_for_the_same_number_have_one_winner(self):
        outcomes = self.race(lambda: self.load("B2", "SAME"), lambda: self.load("C2", "SAME"))
        self.assertCountEqual(outcomes, ["committed", "conflict"])
        pallet = Pallet.objects.get()
        self.assertEqual(StockMovement.objects.get().location_id, pallet.location_id)

    def test_simultaneous_unloads_emit_only_one_unload_event(self):
        pallet_id = self.load("B2", "SINGLE").pk

        def unload():
            unload_pallet(location="B2", pallet_id=pallet_id)

        self.assertCountEqual(self.race(unload, unload), ["committed", "conflict"])
        self.assertFalse(Pallet.objects.exists())
        self.assertEqual(StockMovement.objects.filter(kind="unload").count(), 1)

    def test_event_failure_rolls_back_the_stock_write(self):
        with patch("warehouse.services.StockMovement.objects.create", side_effect=IntegrityError("test error")):
            with self.assertRaises(IntegrityError):
                self.load("B2", "ROLLBACK")
        self.assertFalse(Pallet.objects.exists())
        self.assertFalse(StockMovement.objects.exists())


class FilePersistenceTest(SimpleTestCase):
    def test_separate_processes_share_the_stock_and_history_on_disk(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / "evaluation.sqlite3"
            environment = os.environ | {"SQLITE_PATH": str(database)}

            def manage(*arguments):
                result = subprocess.run(
                    [sys.executable, "manage.py", *arguments],
                    cwd=settings.BASE_DIR,
                    env=environment,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout

            manage("migrate", "--noinput")
            manage(
                "shell", "--verbosity", "0", "--command",
                "from warehouse.services import load_pallet; "
                "load_pallet(destination='B2', pallet_number='PERSISTED', "
                "barcode='0042', product_name='Synthetic box', quantity=4)",
            )
            self.assertTrue(database.is_file())
            data = manage(
                "shell", "--verbosity", "0", "--command",
                "from warehouse.models import Pallet, StockMovement; "
                "pallet = Pallet.objects.get(location_id='B2'); "
                "movement = StockMovement.objects.get(location_id='B2'); "
                "print(pallet.pallet_number, pallet.quantity, movement.kind, movement.pallet_number)",
            )
            self.assertEqual(data.strip(), "PERSISTED 4 load PERSISTED")
