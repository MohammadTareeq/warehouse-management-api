from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


TRANSFER_POINT = "A1"
LOCATION_CODES = tuple(f"{column}{row}" for row in range(1, 6) for column in "ABCDE")
STORAGE_CAPACITY = len(LOCATION_CODES) - 1
MAX_QUANTITY = 2_147_483_647


class Role(models.TextChoices):
    ADMIN = "admin", "Admin"
    AUDITOR = "auditor", "Auditor"
    TECHNICIAN = "technician", "Technician"


MANAGED_ROLES = (Role.AUDITOR, Role.TECHNICIAN)


class Location(models.Model):
    code = models.CharField(primary_key=True, max_length=2)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(code__in=LOCATION_CODES), name="warehouse_valid_cell"),
        ]


class Pallet(models.Model):
    pallet_number = models.CharField(max_length=64, unique=True)
    barcode = models.CharField(max_length=128)
    product_name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()
    location = models.OneToOneField(Location, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(location=TRANSFER_POINT), name="warehouse_pallet_storage_only"
            ),
            models.CheckConstraint(
                condition=Q(quantity__range=(1, MAX_QUANTITY)), name="warehouse_positive_quantity"
            ),
        ]


class Shuttle(models.Model):
    class Status(models.TextChoices):
        IDLE = "idle", "Idle"
        BUSY = "busy", "Busy"
        OFFLINE = "offline", "Offline"

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    identifier = models.CharField(max_length=40)
    status = models.CharField(max_length=12, choices=Status.choices)
    battery_percentage = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="warehouse_single_shuttle"),
            models.CheckConstraint(
                condition=Q(battery_percentage__range=(0, 100)), name="warehouse_valid_battery"
            ),
            models.CheckConstraint(
                condition=Q(status__in=["idle", "busy", "offline"]), name="warehouse_valid_shuttle_status"
            ),
        ]


class StockMovement(models.Model):
    class Kind(models.TextChoices):
        LOAD = "load", "Load"
        UNLOAD = "unload", "Unload"

    kind = models.CharField(max_length=6, choices=Kind.choices)
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    pallet_number = models.CharField(max_length=64)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=["load", "unload"]), name="warehouse_valid_movement_kind"
            ),
            models.CheckConstraint(
                condition=~Q(location=TRANSFER_POINT), name="warehouse_movement_storage_only"
            ),
        ]


class DemoAccount(models.Model):
    role = models.CharField(primary_key=True, max_length=12, choices=Role.choices)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(role__in=Role.values), name="warehouse_valid_demo_role"),
        ]
