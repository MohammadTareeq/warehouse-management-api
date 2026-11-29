import os
from datetime import UTC, datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from ...accounts import set_role
from ...models import LOCATION_CODES, TRANSFER_POINT, DemoAccount, Location, Pallet, Role, Shuttle, StockMovement
from ...services import lock_warehouse


User = get_user_model()

DEMO_MOVEMENTS = (
    (-7, "load", "B2", "DEMO-1001"),
    (-6, "load", "C3", "DEMO-1002"),
    (-5, "load", "D4", "DEMO-1003"),
    (-4, "unload", "C3", "DEMO-1002"),
    (-3, "load", "E5", "DEMO-1004"),
    (-2, "unload", "D4", "DEMO-1003"),
    (-1, "load", "A2", "DEMO-1005"),
)

DEMO_PALLETS = (
    ("B2", "DEMO-1001", "0001001", "Packing cartons", 32),
    ("E5", "DEMO-1004", "0001004", "Shelf brackets", 18),
    ("A2", "DEMO-1005", "0001005", "Protective sleeves", 40),
)


def read_credentials():
    credentials = []
    missing = []
    for role in Role:
        username_var = f"EVAL_{role.value.upper()}_USERNAME"
        password_var = f"EVAL_{role.value.upper()}_PASSWORD"
        username = User.normalize_username(os.environ.get(username_var, ""))
        password = os.environ.get(password_var, "")
        if not username.strip():
            missing.append(username_var)
        if not password.strip():
            missing.append(password_var)
        if username.strip():
            try:
                User._meta.get_field("username").clean(username, User())
            except ValidationError as error:
                raise CommandError(f"{username_var} must contain a valid Django username.") from error
        credentials.append((role, username, password))
    if missing:
        raise CommandError(f"Set these evaluation variables before seeding: {', '.join(missing)}.")
    if len({username for _, username, _ in credentials}) != len(credentials):
        raise CommandError("Supply a different evaluation username for each role.")
    return credentials


def seed_account(role, username, password):
    binding = DemoAccount.objects.filter(pk=role).first()
    matching_users = User.objects.filter(username=username)
    if binding is None:
        if matching_users.exists():
            raise CommandError(f"The {role.label} evaluation username belongs to an existing non-demo account.")
        user = User.objects.create_user(username=username, password=password)
        DemoAccount.objects.create(role=role, user=user)
    else:
        user = User.objects.select_for_update().get(pk=binding.user_id)
        if matching_users.exclude(pk=user.pk).exists():
            raise CommandError(f"The {role.label} evaluation username belongs to a different account.")
        changed = []
        if user.username != username:
            user.username = username
            changed.append("username")
        if not user.check_password(password):
            user.set_password(password)
            changed.append("password")
        if not user.is_active:
            user.is_active = True
            changed.append("is_active")
        if changed:
            user.save(update_fields=changed)
    set_role(user, role)


def seed_warehouse():
    existing_codes = set(Location.objects.values_list("code", flat=True))
    Location.objects.bulk_create([Location(code=code) for code in LOCATION_CODES if code not in existing_codes])
    Shuttle.objects.get_or_create(
        pk=1, defaults={"identifier": "SHUTTLE-01", "status": Shuttle.Status.IDLE, "battery_percentage": 86}
    )
    if StockMovement.objects.exists() or Pallet.objects.exists():
        return False

    today = timezone.now().astimezone(UTC).date()
    StockMovement.objects.bulk_create([
        StockMovement(
            kind=kind,
            location_id=location,
            pallet_number=number,
            occurred_at=datetime.combine(today + timedelta(days=offset), time(12), tzinfo=UTC),
        )
        for offset, kind, location, number in DEMO_MOVEMENTS
    ])
    Pallet.objects.bulk_create([
        Pallet(location_id=location, pallet_number=number, barcode=barcode, product_name=product, quantity=quantity)
        for location, number, barcode, product, quantity in DEMO_PALLETS
    ])
    return True


class Command(BaseCommand):
    help = "Prepare evaluation accounts and initial synthetic warehouse data."

    def handle(self, *args, **options):
        credentials = read_credentials()
        try:
            with transaction.atomic():
                Location.objects.get_or_create(pk=TRANSFER_POINT)
                lock_warehouse()
                for role, username, password in credentials:
                    seed_account(role, username, password)
                created_stock = seed_warehouse()
        except IntegrityError as error:
            raise CommandError("Demo setup conflicted with existing data. No seed changes were saved.") from error

        self.stdout.write(self.style.SUCCESS("Evaluation accounts are ready."))
        if created_stock:
            self.stdout.write("Created initial synthetic stock and occupancy history.")
        else:
            self.stdout.write("Preserved existing stock and occupancy history.")
