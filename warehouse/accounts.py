from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import IntegrityError
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound

from .models import Role
from .serializers import validate_user_password
from .services import Conflict, write_transaction


User = get_user_model()


def set_role(user, role):
    group, _ = Group.objects.get_or_create(name=role)
    other_roles = user.groups.filter(name__in=Role.values).exclude(pk=group.pk)
    user.groups.remove(*other_roles)
    user.groups.add(group)


def create_user(*, username, password, role):
    try:
        with write_transaction():
            user = User.objects.create_user(username=username, password=password)
            set_role(user, role)
            return user
    except IntegrityError as error:
        if User.objects.filter(username=username).exists():
            raise Conflict("That username is already in use.") from error
        raise


def managed_user(pk):
    user = get_object_or_404(User.objects.select_for_update(), pk=pk)
    roles = user.groups.filter(name__in=Role.values)
    if user.is_staff or user.is_superuser or roles.filter(name=Role.ADMIN).exists():
        raise Conflict("Administrator and privileged accounts are protected from these changes.")
    if not roles.exists():
        raise NotFound("Warehouse user not found.")
    return user


def assign_role(pk, role):
    with write_transaction():
        user = managed_user(pk)
        set_role(user, role)
        return user


def reset_password(pk, password):
    with write_transaction():
        user = managed_user(pk)
        validate_user_password(password, user)
        user.set_password(password)
        user.save(update_fields=["password"])


def deactivate_user(pk):
    with write_transaction():
        user = managed_user(pk)
        if user.is_active:
            user.is_active = False
            user.set_unusable_password()
            user.save(update_fields=["is_active", "password"])
        return user
