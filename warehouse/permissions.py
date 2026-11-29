from rest_framework.permissions import BasePermission

from .models import Role


def get_role(user):
    if not user.is_authenticated:
        return None
    # User management prefetches groups for the list response.
    roles = [group.name for group in user.groups.all() if group.name in Role.values]
    return roles[0] if len(roles) == 1 else None


class WarehouseAccess(BasePermission):
    allowed_roles = Role.values

    def has_permission(self, request, view):
        return request.user.is_active and get_role(request.user) in self.allowed_roles


class StockAccess(WarehouseAccess):
    allowed_roles = (Role.ADMIN, Role.TECHNICIAN)


class DashboardAccess(WarehouseAccess):
    allowed_roles = (Role.ADMIN, Role.AUDITOR)


class AdminAccess(WarehouseAccess):
    allowed_roles = (Role.ADMIN,)
