from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from rest_framework import serializers

from .models import MANAGED_ROLES, MAX_QUANTITY, TRANSFER_POINT, Location, Pallet, Shuttle
from .permissions import get_role


User = get_user_model()


class TextInput(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            raise serializers.ValidationError("Enter a text value.")
        return super().to_internal_value(data)


class LoginInput(serializers.Serializer):
    username = TextInput(max_length=150, trim_whitespace=False)
    password = TextInput(write_only=True, trim_whitespace=False)

    def validate_username(self, username):
        return User.normalize_username(username)


class UserOutput(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "username", "role", "is_active")

    def get_role(self, user):
        return get_role(user)


class RoleInput(serializers.Serializer):
    role = serializers.ChoiceField(choices=MANAGED_ROLES)


class CreateUserInput(RoleInput):
    username = TextInput(max_length=150, validators=User._meta.get_field("username").validators)
    password = TextInput(max_length=128, write_only=True, trim_whitespace=False)

    def validate(self, data):
        data["username"] = User.normalize_username(data["username"])
        if len(data["username"]) > 150:
            raise serializers.ValidationError({"username": ["Username exceeds 150 characters after normalization."]})
        validate_user_password(data["password"], User(username=data["username"]))
        return data


class PasswordInput(serializers.Serializer):
    password = TextInput(max_length=128, write_only=True, trim_whitespace=False)


def validate_user_password(password, user):
    try:
        validate_password(password, user)
    except ValidationError as error:
        raise serializers.ValidationError({"password": error.messages}) from error


class PalletOutput(serializers.ModelSerializer):
    location = serializers.CharField(source="location_id")

    class Meta:
        model = Pallet
        fields = ("id", "pallet_number", "barcode", "product_name", "quantity", "location")


class LocationOutput(serializers.ModelSerializer):
    kind = serializers.SerializerMethodField()
    state = serializers.SerializerMethodField()
    pallet = PalletOutput(read_only=True, allow_null=True)

    class Meta:
        model = Location
        fields = ("code", "kind", "state", "pallet")

    def get_kind(self, location):
        return "transfer" if location.code == TRANSFER_POINT else "storage"

    def get_state(self, location):
        if location.code == TRANSFER_POINT:
            return "transfer"
        return "occupied" if getattr(location, "pallet", None) else "free"


class ShuttleOutput(serializers.ModelSerializer):
    class Meta:
        model = Shuttle
        fields = ("identifier", "status", "battery_percentage")


class StorageLocationInput(TextInput):
    def __init__(self):
        super().__init__(max_length=2)

    def to_internal_value(self, data):
        code = super().to_internal_value(data).upper()
        if code == TRANSFER_POINT:
            raise serializers.ValidationError("A1 is the transfer point. Choose a storage location.")
        if not Location.objects.filter(pk=code).exists():
            raise serializers.ValidationError("This storage location does not exist.")
        return code


class StrictIntegerInput(serializers.IntegerField):
    def to_internal_value(self, data):
        if not isinstance(data, int) or isinstance(data, bool):
            raise serializers.ValidationError("Enter a whole number as a JSON integer.")
        return super().to_internal_value(data)


class LoadInput(serializers.Serializer):
    pallet_number = TextInput(max_length=64)
    barcode = TextInput(max_length=128)
    product_name = TextInput(max_length=200)
    quantity = StrictIntegerInput(min_value=1, max_value=MAX_QUANTITY)
    destination = StorageLocationInput()


class UnloadInput(serializers.Serializer):
    location = StorageLocationInput()
    pallet_id = StrictIntegerInput(min_value=1, max_value=9_223_372_036_854_775_807)
