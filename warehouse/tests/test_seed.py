import os
from datetime import timedelta
from io import StringIO
from secrets import token_urlsafe
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from warehouse.accounts import set_role
from warehouse.models import DemoAccount, Location, Pallet, Role, Shuttle, StockMovement
from warehouse.permissions import get_role
from warehouse.services import historical_occupancy, load_pallet, unload_pallet


User = get_user_model()


class SeedDemoTests(TestCase):
    def setUp(self):
        self.environment = {}
        for role in Role:
            prefix = f"EVAL_{role.value.upper()}"
            self.environment[f"{prefix}_USERNAME"] = f"test_eval_{role}"
            self.environment[f"{prefix}_PASSWORD"] = token_urlsafe(24)

    def seed(self, **changes):
        with patch.dict(os.environ, self.environment | changes):
            output = StringIO()
            call_command("seed_demo", stdout=output)
            return output.getvalue()

    def test_seed_aligns_the_history_and_stock_and_does_not_restore_unloaded_pallets(self):
        start = timezone.now()
        with patch("warehouse.services.timezone.now", return_value=start):
            output = self.seed()
            self.assertEqual(Location.objects.count(), 25)
            self.assertEqual(Pallet.objects.count(), 3)
            self.assertEqual(Shuttle.objects.get().battery_percentage, 86)
            self.assertEqual(StockMovement.objects.count(), 7)
            self.assertEqual([day["occupied"] for day in historical_occupancy()], [1, 2, 3, 2, 3, 2, 3])
            for role in Role:
                user = DemoAccount.objects.get(role=role).user
                self.assertEqual(get_role(user), role)
                password = self.environment[f"EVAL_{role.value.upper()}_PASSWORD"]
                self.assertTrue(user.check_password(password))
                self.assertNotIn(password, output)

            unrelated = User.objects.create_user(username="unrelated_account")
            set_role(unrelated, Role.AUDITOR)
            initial = Pallet.objects.get(location_id="B2")
            unload_pallet(location="B2", pallet_id=initial.pk)
            replacement = load_pallet(
                destination="C3", pallet_number="EXTRA", barcode="001", product_name="Synthetic product", quantity=1
            )
            Shuttle.objects.update(battery_percentage=48)
            current_stock = set(Pallet.objects.values_list("pk", flat=True))
            admin_hash = DemoAccount.objects.get(role=Role.ADMIN).user.password

        with patch("warehouse.services.timezone.now", return_value=start + timedelta(days=2)):
            self.seed()
            self.assertEqual([day["occupied"] for day in historical_occupancy()], [3, 2, 3, 2, 3, 3, 3])

        self.assertEqual(set(Pallet.objects.values_list("pk", flat=True)), current_stock)
        self.assertFalse(Pallet.objects.filter(pk=initial.pk).exists())
        self.assertTrue(Pallet.objects.filter(pk=replacement.pk).exists())
        self.assertEqual(StockMovement.objects.count(), 9)
        self.assertEqual(Shuttle.objects.get().battery_percentage, 48)
        self.assertEqual(DemoAccount.objects.count(), 3)
        self.assertEqual(User.objects.count(), 4)
        self.assertEqual(DemoAccount.objects.get(role=Role.ADMIN).user.password, admin_hash)
        self.assertEqual(get_role(User.objects.get(pk=unrelated.pk)), Role.AUDITOR)

    def test_seed_updates_only_the_tracked_account(self):
        self.seed()
        technician = DemoAccount.objects.get(role=Role.TECHNICIAN).user
        technician.is_active = False
        technician.set_unusable_password()
        technician.save(update_fields=["is_active", "password"])
        set_role(technician, Role.AUDITOR)
        password = token_urlsafe(24)
        self.seed(EVAL_TECHNICIAN_USERNAME="renamed_operator", EVAL_TECHNICIAN_PASSWORD=password)
        technician.refresh_from_db()
        self.assertEqual(technician.username, "renamed_operator")
        self.assertTrue(technician.is_active)
        self.assertTrue(technician.check_password(password))
        self.assertEqual(get_role(technician), Role.TECHNICIAN)
        self.assertEqual(User.objects.count(), 3)

    def test_seed_refuses_collision_and_rolls_back_all_changes(self):
        existing = User.objects.create_user(
            username=self.environment["EVAL_AUDITOR_USERNAME"], password=token_urlsafe(24)
        )
        original_hash = existing.password
        set_role(existing, Role.TECHNICIAN)
        with self.assertRaisesMessage(CommandError, "existing non-demo account"):
            self.seed()
        self.assertEqual(User.objects.count(), 1)
        existing.refresh_from_db()
        self.assertEqual(existing.password, original_hash)
        self.assertEqual(get_role(existing), Role.TECHNICIAN)
        self.assertFalse(DemoAccount.objects.exists())
        self.assertFalse(Pallet.objects.exists())
        self.assertFalse(StockMovement.objects.exists())

    def test_seed_rejects_missing_credentials_without_writes(self):
        with self.assertRaisesMessage(CommandError, "EVAL_TECHNICIAN_PASSWORD"):
            self.seed(EVAL_TECHNICIAN_PASSWORD="")
        self.assertFalse(User.objects.exists())
        self.assertFalse(DemoAccount.objects.exists())

    def test_seed_does_not_add_synthetic_history_to_an_existing_warehouse(self):
        pallet = load_pallet(
            destination="A2", pallet_number="ORIGINAL", barcode="00001", product_name="Original stock", quantity=3
        )
        unload_pallet(location="A2", pallet_id=pallet.pk)
        self.seed()
        self.assertFalse(Pallet.objects.exists())
        self.assertEqual(StockMovement.objects.count(), 2)
        self.assertTrue(Shuttle.objects.exists())
        self.assertEqual(DemoAccount.objects.count(), 3)
