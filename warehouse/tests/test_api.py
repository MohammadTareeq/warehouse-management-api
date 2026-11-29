from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import identify_hasher
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient, APITestCase

from warehouse.accounts import set_role
from warehouse.models import MAX_QUANTITY, Location, Pallet, Role, Shuttle, StockMovement


User = get_user_model()
AUTH = "/api/auth"
WAREHOUSE = "/api/warehouse"
USERS = "/api/users/"


def load_payload(destination="B2", number="TEST-PALLET"):
    return {
        "destination": destination,
        "pallet_number": number,
        "barcode": "00042",
        "product_name": "Synthetic cartons",
        "quantity": 8,
    }


def signed_in(user, password):
    client = APIClient(enforce_csrf_checks=True)
    csrf = client.get(f"{AUTH}/csrf/").json()["csrf_token"]
    response = client.post(
        f"{AUTH}/login/",
        {"username": user.username, "password": password},
        format="json",
        HTTP_X_CSRFTOKEN=csrf,
    )
    assert response.status_code == 200, response.status_code
    client.credentials(HTTP_X_CSRFTOKEN=response.json()["csrf_token"])
    return client


class WarehouseAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = token_urlsafe(24)
        cls.users = {}
        for role in Role:
            user = User.objects.create_user(username=f"test_{role}", password=cls.password)
            set_role(user, role)
            cls.users[role] = user
        Shuttle.objects.create(identifier="TEST-SHUTTLE", status=Shuttle.Status.IDLE, battery_percentage=77)

    def login_as(self, role):
        return signed_in(self.users[role], self.password)

    def test_login_requires_csrf_rotates_token_and_supports_current_user_and_logout(self):
        client = APIClient(enforce_csrf_checks=True)
        body = {"username": self.users[Role.TECHNICIAN].username, "password": self.password}
        self.assertEqual(client.post(f"{AUTH}/login/", body, format="json").status_code, 403)
        csrf = client.get(f"{AUTH}/csrf/").json()["csrf_token"]
        self.assertTrue(client.cookies["csrftoken"]["httponly"])
        self.assertEqual(client.post(
            f"{AUTH}/login/", body, format="json", HTTP_X_CSRFTOKEN=csrf,
            HTTP_ORIGIN="https://untrusted.example",
        ).status_code, 403)
        response = client.post(f"{AUTH}/login/", body, format="json", HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(client.cookies[settings.SESSION_COOKIE_NAME]["httponly"])
        self.assertEqual(client.get(f"{AUTH}/me/").json(), response.json()["user"])
        self.assertEqual(client.post(f"{AUTH}/logout/").status_code, 403)
        self.assertEqual(client.post(f"{AUTH}/logout/", HTTP_X_CSRFTOKEN=csrf).status_code, 403)
        another_browser = APIClient()
        another_browser.cookies[settings.SESSION_COOKIE_NAME] = client.cookies[settings.SESSION_COOKIE_NAME].value
        new_csrf = response.json()["csrf_token"]
        self.assertEqual(client.post(f"{AUTH}/logout/", HTTP_X_CSRFTOKEN=new_csrf).status_code, 204)
        self.assertEqual(client.get(f"{AUTH}/me/").status_code, 403)
        self.assertEqual(another_browser.get(f"{WAREHOUSE}/map/").status_code, 403)

    def test_invalid_login_and_accounts_without_a_single_role(self):
        roleless = User.objects.create_user(username="roleless_user", password=self.password)
        ambiguous = self.users[Role.AUDITOR]
        ambiguous.groups.add(self.users[Role.TECHNICIAN].groups.get())
        client = APIClient(enforce_csrf_checks=True)
        csrf = client.get(f"{AUTH}/csrf/").json()["csrf_token"]
        credentials = (
            ("unknown_user", self.password),
            (roleless.username, self.password),
            (ambiguous.username, self.password),
            (self.users[Role.ADMIN].username, token_urlsafe(24)),
        )
        for username, password in credentials:
            with self.subTest(username=username):
                response = client.post(
                    f"{AUTH}/login/", {"username": username, "password": password},
                    format="json", HTTP_X_CSRFTOKEN=csrf,
                )
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json(), {"detail": "Invalid username or password."})
        self.assertEqual(client.get(f"{AUTH}/me/").status_code, 403)

    def test_role_matrix_for_reads_and_protected_mutations(self):
        self.assertEqual(self.client.get(f"{WAREHOUSE}/map/").status_code, 403)
        self.assertEqual(self.client.post(f"{WAREHOUSE}/load/", load_payload(), format="json").status_code, 403)
        for role in Role:
            with self.subTest(role=role):
                client = self.login_as(role)
                self.assertEqual(client.get(f"{WAREHOUSE}/map/").status_code, 200)
                self.assertEqual(client.get(f"{WAREHOUSE}/locations/A1/").status_code, 200)
                self.assertEqual(client.get(f"{WAREHOUSE}/shuttle/").json()["battery_percentage"], 77)
                dashboard_status = 403 if role == Role.TECHNICIAN else 200
                self.assertEqual(client.get(f"{WAREHOUSE}/dashboard/").status_code, dashboard_status)
                admin_status = 200 if role == Role.ADMIN else 403
                self.assertEqual(client.get(USERS).status_code, admin_status)
                if role != Role.ADMIN:
                    admin = self.users[Role.ADMIN].pk
                    self.assertEqual(client.post(USERS, {}, format="json").status_code, 403)
                    self.assertEqual(client.patch(f"{USERS}{admin}/role/", {}, format="json").status_code, 403)
                    self.assertEqual(client.post(f"{USERS}{admin}/password/", {}, format="json").status_code, 403)
                    self.assertEqual(client.post(f"{USERS}{admin}/deactivate/").status_code, 403)
                if role == Role.AUDITOR:
                    self.assertEqual(client.post(f"{WAREHOUSE}/load/", load_payload(), format="json").status_code, 403)
                    self.assertEqual(client.post(
                        f"{WAREHOUSE}/unload/", {"location": "B2", "pallet_id": 1}, format="json"
                    ).status_code, 403)
        self.assertFalse(Pallet.objects.exists())

    def test_load_and_unload_update_all_stock_reads(self):
        technician = self.login_as(Role.TECHNICIAN)
        auditor = self.login_as(Role.AUDITOR)
        response = technician.post(f"{WAREHOUSE}/load/", load_payload("b2"), format="json")
        self.assertEqual(response.status_code, 201)
        pallet = response.json()
        self.assertEqual(pallet["barcode"], "00042")
        self.assertEqual(pallet["location"], "B2")
        self.assertEqual(auditor.get(f"{WAREHOUSE}/pallets/{pallet['id']}/").json(), pallet)
        warehouse = auditor.get(f"{WAREHOUSE}/map/").json()
        self.assertEqual(len(warehouse["locations"]), 25)
        self.assertEqual(warehouse["locations"][0], {
            "code": "A1", "kind": "transfer", "state": "transfer", "pallet": None,
        })
        self.assertEqual(warehouse["occupancy"], {"capacity": 24, "occupied": 1, "free": 23})
        detail = auditor.get(f"{WAREHOUSE}/locations/B2/").json()
        self.assertEqual(detail["state"], "occupied")
        self.assertEqual(detail["pallet"], pallet)
        self.assertEqual(auditor.get(f"{WAREHOUSE}/locations/X1/").status_code, 404)
        response = technician.post(
            f"{WAREHOUSE}/unload/", {"location": "B2", "pallet_id": pallet["id"]}, format="json"
        )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(auditor.get(f"{WAREHOUSE}/locations/B2/").json()["state"], "free")
        self.assertEqual(auditor.get(f"{WAREHOUSE}/pallets/{pallet['id']}/").status_code, 404)
        self.assertEqual(auditor.get(f"{WAREHOUSE}/map/").json()["occupancy"]["free"], 24)
        self.assertEqual(list(StockMovement.objects.order_by("pk").values_list("kind", flat=True)), ["load", "unload"])
        self.assertFalse(Pallet.objects.filter(location_id="A1").exists())

    def test_authenticated_mutations_reject_missing_invalid_and_cross_origin_csrf(self):
        technician = self.login_as(Role.TECHNICIAN)
        self.assertEqual(technician.post(
            f"{WAREHOUSE}/load/", load_payload(), format="json",
            HTTP_ORIGIN="https://untrusted.example",
        ).status_code, 403)
        technician.credentials(HTTP_X_CSRFTOKEN="x" * 64)
        self.assertEqual(technician.post(
            f"{WAREHOUSE}/load/", load_payload(), format="json",
        ).status_code, 403)
        technician.credentials()
        self.assertEqual(technician.post(f"{WAREHOUSE}/load/", load_payload(), format="json").status_code, 403)
        admin = self.login_as(Role.ADMIN)
        admin.credentials()
        self.assertEqual(admin.post(USERS, {}, format="json").status_code, 403)
        self.assertFalse(StockMovement.objects.exists())

    def test_stock_validation_rejects_bad_inputs(self):
        client = self.login_as(Role.TECHNICIAN)
        cases = (
            ("destination", "A1"), ("destination", "Z9"), ("destination", "  "),
            ("pallet_number", ""), ("barcode", 42), ("barcode", " "),
            ("product_name", " "), ("quantity", 0), ("quantity", -1),
            ("quantity", 1.5), ("quantity", "2"), ("quantity", True), ("quantity", MAX_QUANTITY + 1),
        )
        for field, value in cases:
            with self.subTest(field=field, value=value):
                payload = {**load_payload(), field: value}
                response = client.post(f"{WAREHOUSE}/load/", payload, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json())
        for field in load_payload():
            with self.subTest(missing=field):
                payload = load_payload()
                del payload[field]
                response = client.post(f"{WAREHOUSE}/load/", payload, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json())
        response = client.post(f"{WAREHOUSE}/unload/", {"location": "A1", "pallet_id": 1}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Pallet.objects.exists())
        self.assertFalse(StockMovement.objects.exists())

    def test_all_storage_cells_can_fill_and_unload_recovers_capacity(self):
        technician = self.login_as(Role.TECHNICIAN)
        codes = [f"{column}{row}" for row in range(1, 6) for column in "ABCDE" if (column, row) != ("A", 1)]
        for code in codes:
            with self.subTest(code=code):
                reply = technician.post(f"{WAREHOUSE}/load/", load_payload(code, "FULL-" + code), format="json")
                self.assertEqual(reply.status_code, 201)
        state = technician.get(f"{WAREHOUSE}/map/").json()
        self.assertEqual(len(state["locations"]), 25)
        self.assertEqual(state["occupancy"], {"capacity": 24, "occupied": 24, "free": 0})
        self.assertEqual(
            {cell["code"] for cell in state["locations"] if cell["state"] == "occupied"}, set(codes)
        )
        reply = technician.post(f"{WAREHOUSE}/load/", load_payload("B2", "EXTRA"), format="json")
        self.assertEqual(reply.status_code, 409)
        pallet = Pallet.objects.get(location_id="B2")
        reply = technician.post(
            f"{WAREHOUSE}/unload/", {"location": "B2", "pallet_id": pallet.pk}, format="json",
        )
        self.assertEqual(reply.status_code, 204)
        self.assertEqual(technician.get(f"{WAREHOUSE}/map/").json()["occupancy"]["free"], 1)
        self.assertEqual(StockMovement.objects.count(), 25)

    def test_stock_conflicts_and_stale_unload_preserve_replacement(self):
        client = self.login_as(Role.ADMIN)
        first = client.post(f"{WAREHOUSE}/load/", load_payload(), format="json").json()
        for payload in (load_payload(number="ANOTHER"), load_payload(destination="C3")):
            response = client.post(f"{WAREHOUSE}/load/", payload, format="json")
            self.assertEqual(response.status_code, 409)
        unload = {"location": "B2", "pallet_id": first["id"]}
        self.assertEqual(client.post(f"{WAREHOUSE}/unload/", unload, format="json").status_code, 204)
        self.assertEqual(client.post(f"{WAREHOUSE}/unload/", unload, format="json").status_code, 409)
        replacement = client.post(f"{WAREHOUSE}/load/", load_payload(), format="json")
        self.assertEqual(replacement.status_code, 201)
        self.assertEqual(client.post(f"{WAREHOUSE}/unload/", unload, format="json").status_code, 409)
        self.assertEqual(Pallet.objects.get(location_id="B2").pk, replacement.json()["id"])
        self.assertEqual(StockMovement.objects.count(), 3)

    def test_database_enforces_location_uniqueness_transfer_and_quantity(self):
        payload = load_payload()
        payload.pop("destination")
        Pallet.objects.create(location_id="B2", **payload)
        cases = (
            ("B2", {"pallet_number": "NEW-NUMBER"}),
            ("A1", {"pallet_number": "NEW-NUMBER"}),
            ("C2", {}),
            ("C2", {"pallet_number": "NEW-NUMBER", "quantity": 0}),
        )
        for location, changes in cases:
            with self.subTest(location=location, changes=changes):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    Pallet.objects.create(location_id=location, **{**payload, **changes})
        with self.assertRaises(IntegrityError), transaction.atomic():
            Location.objects.create(code="Z1")

    def test_user_management_role_password_reset_and_deactivation(self):
        admin = self.login_as(Role.ADMIN)
        password = token_urlsafe(24)
        new_password = token_urlsafe(24)
        body = {"username": "new_operator", "password": password, "role": "technician"}
        created = admin.post(USERS, body, format="json")
        self.assertEqual(created.status_code, 201)
        self.assertNotIn("password", created.json())
        user = User.objects.get(pk=created.json()["id"])
        user_url = f"{USERS}{user.pk}"
        self.assertNotEqual(user.password, password)
        self.assertEqual(identify_hasher(user.password).algorithm, "pbkdf2_sha256")
        self.assertEqual(admin.post(USERS, body, format="json").status_code, 409)
        self.assertEqual(admin.post(
            USERS, {**body, "username": "another_operator", "password": "short"}, format="json"
        ).status_code, 400)
        active_session = signed_in(user, password)
        self.assertEqual(admin.patch(f"{user_url}/role/", {"role": "auditor"}, format="json").status_code, 200)
        self.assertEqual(active_session.get(f"{AUTH}/me/").json()["role"], "auditor")
        self.assertEqual(active_session.post(f"{WAREHOUSE}/load/", load_payload(), format="json").status_code, 403)
        self.assertEqual(admin.post(
            f"{user_url}/password/", {"password": new_password}, format="json"
        ).status_code, 204)
        self.assertEqual(active_session.get(f"{WAREHOUSE}/map/").status_code, 403)
        self.assertFalse(User.objects.get(pk=user.pk).check_password(password))
        new_session = signed_in(user, new_password)
        self.assertEqual(admin.post(f"{user_url}/deactivate/").json()["is_active"], False)
        self.assertEqual(new_session.get(f"{WAREHOUSE}/map/").status_code, 403)
        user.refresh_from_db()
        self.assertFalse(user.has_usable_password())
        csrf = new_session.get(f"{AUTH}/csrf/").json()["csrf_token"]
        self.assertEqual(new_session.post(
            f"{AUTH}/login/", {"username": user.username, "password": new_password},
            format="json", HTTP_X_CSRFTOKEN=csrf,
        ).status_code, 401)
        self.assertEqual(admin.post(f"{user_url}/deactivate/").status_code, 200)

    def test_admin_api_cannot_escalate_roles_or_disable_admin(self):
        admin = self.login_as(Role.ADMIN)
        admin_url = f"{USERS}{self.users[Role.ADMIN].pk}"
        other_url = f"{USERS}{self.users[Role.AUDITOR].pk}"
        self.assertEqual(admin.post(
            USERS, {"username": "new_admin", "password": token_urlsafe(24), "role": "admin"}, format="json"
        ).status_code, 400)
        self.assertEqual(admin.patch(f"{other_url}/role/", {"role": "admin"}, format="json").status_code, 400)
        self.assertEqual(admin.patch(f"{admin_url}/role/", {"role": "auditor"}, format="json").status_code, 409)
        self.assertEqual(admin.post(
            f"{admin_url}/password/", {"password": token_urlsafe(24)}, format="json"
        ).status_code, 409)
        self.assertEqual(admin.post(f"{admin_url}/deactivate/").status_code, 409)
        self.assertEqual(admin.get(f"{AUTH}/me/").json()["role"], "admin")

    def test_history_counts_seven_completed_utc_days_and_carries_forward(self):
        today = datetime(2026, 6, 8, tzinfo=UTC)
        for kind, hours_ago in (("load", 216), ("load", 168), ("unload", 1), ("load", 0)):
            StockMovement.objects.create(
                kind=kind, location_id="B2", pallet_number="HISTORICAL",
                occurred_at=today - timedelta(hours=hours_ago),
            )
        with patch("warehouse.services.timezone.now", return_value=today):
            response = self.login_as(Role.AUDITOR).get(f"{WAREHOUSE}/dashboard/")
        history = response.json()["history"]
        self.assertEqual(response.json()["timezone"], "UTC")
        self.assertEqual([day["date"] for day in history], [f"2026-06-0{n}" for n in range(1, 8)])
        self.assertEqual([day["occupied"] for day in history], [2, 2, 2, 2, 2, 2, 1])
        self.assertTrue(all(day["occupied"] + day["free"] == 24 for day in history))
