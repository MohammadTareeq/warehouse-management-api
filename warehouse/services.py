import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, time, timedelta

from django.db import IntegrityError, OperationalError, transaction
from django.db.models import Case, Sum, Value, When
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import APIException

from .models import STORAGE_CAPACITY, TRANSFER_POINT, Location, Pallet, StockMovement


class Conflict(APIException):
    status_code = 409
    default_code = "conflict"


@contextmanager
def write_transaction():
    try:
        with transaction.atomic():
            yield
    except OperationalError as error:
        engine_error = error.__cause__
        sqlite_code = getattr(engine_error, "sqlite_errorcode", 0) & 0xFF
        sqlstate = getattr(engine_error, "sqlstate", None)
        if sqlite_code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or sqlstate in (
            "40001", "40P01",
        ):
            raise Conflict("Another database write is in progress. Refresh and try again.") from error
        raise


def lock_warehouse():
    # A1 is always present. PostgreSQL locks this row and SQLite starts an IMMEDIATE transaction.
    Location.objects.select_for_update().get(pk=TRANSFER_POINT)


def load_pallet(*, destination, pallet_number, barcode, product_name, quantity):
    try:
        with write_transaction():
            lock_warehouse()
            if Pallet.objects.filter(location_id=destination).exists():
                raise Conflict(f"Location {destination} is already occupied.")
            if Pallet.objects.filter(pallet_number=pallet_number).exists():
                raise Conflict("That pallet number is already in active stock.")
            pallet = Pallet.objects.create(
                location_id=destination,
                pallet_number=pallet_number,
                barcode=barcode,
                product_name=product_name,
                quantity=quantity,
            )
            StockMovement.objects.create(
                kind=StockMovement.Kind.LOAD,
                location_id=destination,
                pallet_number=pallet_number,
                occurred_at=timezone.now(),
            )
            return pallet
    except IntegrityError as error:
        if Pallet.objects.filter(location_id=destination).exists():
            raise Conflict(f"Location {destination} is already occupied.") from error
        if Pallet.objects.filter(pallet_number=pallet_number).exists():
            raise Conflict("That pallet number is already in active stock.") from error
        raise


def unload_pallet(*, location, pallet_id):
    with write_transaction():
        lock_warehouse()
        pallet = Pallet.objects.filter(location_id=location).first()
        if pallet is None:
            raise Conflict(f"Location {location} is already free.")
        if pallet.pk != pallet_id:
            raise Conflict(f"The pallet in {location} changed. Refresh before unloading.")
        StockMovement.objects.create(
            kind=StockMovement.Kind.UNLOAD,
            location_id=location,
            pallet_number=pallet.pallet_number,
            occurred_at=timezone.now(),
        )
        pallet.delete()


def warehouse_locations():
    return sorted(
        Location.objects.select_related("pallet"), key=lambda location: (location.code[1], location.code[0])
    )


def location_detail(code):
    return get_object_or_404(Location.objects.select_related("pallet"), pk=code.upper())


def occupancy(occupied_count):
    return {
        "capacity": STORAGE_CAPACITY,
        "occupied": occupied_count,
        "free": STORAGE_CAPACITY - occupied_count,
    }


def historical_occupancy():
    today = timezone.now().astimezone(UTC).date()
    first_day = today - timedelta(days=7)
    start = datetime.combine(first_day, time.min, tzinfo=UTC)
    end = datetime.combine(today, time.min, tzinfo=UTC)
    delta = Case(When(kind=StockMovement.Kind.LOAD, then=Value(1)), default=Value(-1))

    occupied_count = StockMovement.objects.filter(occurred_at__lt=start).aggregate(
        total=Sum(delta, default=0)
    )["total"]
    daily_changes = dict(
        StockMovement.objects.filter(occurred_at__gte=start, occurred_at__lt=end)
        .annotate(day=TruncDate("occurred_at", tzinfo=UTC))
        .values("day")
        .annotate(change=Sum(delta))
        .values_list("day", "change")
    )
    history = []
    for days in range(7):
        day = first_day + timedelta(days=days)
        occupied_count += daily_changes.get(day, 0)
        history.append({"date": day.isoformat(), **occupancy(occupied_count)})
    return history
