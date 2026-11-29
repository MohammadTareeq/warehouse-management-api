from django.contrib.auth import authenticate, get_user_model, login, logout
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import accounts, services
from .models import Pallet, Role, Shuttle
from .permissions import AdminAccess, DashboardAccess, StockAccess, get_role
from .serializers import (
    CreateUserInput,
    LoadInput,
    LocationOutput,
    LoginInput,
    PalletOutput,
    PasswordInput,
    RoleInput,
    ShuttleOutput,
    UnloadInput,
    UserOutput,
)


@never_cache
def csrf_failure(request, reason=""):
    return JsonResponse({"detail": "CSRF verification failed. Fetch a fresh token."}, status=403)


@method_decorator(never_cache, name="dispatch")
class WarehouseAPIView(APIView):
    pass


class CsrfView(WarehouseAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"csrf_token": get_token(request)})


@method_decorator(csrf_protect, name="dispatch")
class LoginView(WarehouseAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        payload = LoginInput(data=request.data)
        payload.is_valid(raise_exception=True)
        user = authenticate(request=request, **payload.validated_data)
        if user is None or get_role(user) is None:
            return Response({"detail": "Invalid username or password."}, status=status.HTTP_401_UNAUTHORIZED)
        login(request, user)
        return Response({"user": UserOutput(user).data, "csrf_token": get_token(request)})


class LogoutView(WarehouseAPIView):
    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CurrentUserView(WarehouseAPIView):
    def get(self, request):
        return Response(UserOutput(request.user).data)


class MapView(WarehouseAPIView):
    def get(self, request):
        locations = services.warehouse_locations()
        occupied = sum(getattr(location, "pallet", None) is not None for location in locations)
        return Response({
            "locations": LocationOutput(locations, many=True).data,
            "occupancy": services.occupancy(occupied),
        })


class LocationView(WarehouseAPIView):
    def get(self, request, code):
        return Response(LocationOutput(services.location_detail(code)).data)


class PalletView(WarehouseAPIView):
    def get(self, request, pk):
        return Response(PalletOutput(get_object_or_404(Pallet, pk=pk)).data)


class LoadView(WarehouseAPIView):
    permission_classes = [StockAccess]

    def post(self, request):
        payload = LoadInput(data=request.data)
        payload.is_valid(raise_exception=True)
        pallet = services.load_pallet(**payload.validated_data)
        return Response(PalletOutput(pallet).data, status=status.HTTP_201_CREATED)


class UnloadView(WarehouseAPIView):
    permission_classes = [StockAccess]

    def post(self, request):
        payload = UnloadInput(data=request.data)
        payload.is_valid(raise_exception=True)
        services.unload_pallet(**payload.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ShuttleView(WarehouseAPIView):
    def get(self, request):
        return Response(ShuttleOutput(get_object_or_404(Shuttle, pk=1)).data)


class DashboardView(WarehouseAPIView):
    permission_classes = [DashboardAccess]

    def get(self, request):
        pallets = list(Pallet.objects.order_by("location_id"))
        return Response({
            "occupancy": services.occupancy(len(pallets)),
            "timezone": "UTC",
            "history": services.historical_occupancy(),
            "pallets": PalletOutput(pallets, many=True).data,
        })


class UserListView(WarehouseAPIView):
    permission_classes = [AdminAccess]

    def get(self, request):
        users = (
            get_user_model().objects.filter(groups__name__in=Role.values)
            .distinct().order_by("username").prefetch_related("groups")
        )
        return Response(UserOutput(users, many=True).data)

    def post(self, request):
        payload = CreateUserInput(data=request.data)
        payload.is_valid(raise_exception=True)
        user = accounts.create_user(**payload.validated_data)
        return Response(UserOutput(user).data, status=status.HTTP_201_CREATED)


class UserRoleView(WarehouseAPIView):
    permission_classes = [AdminAccess]

    def patch(self, request, pk):
        payload = RoleInput(data=request.data)
        payload.is_valid(raise_exception=True)
        return Response(UserOutput(accounts.assign_role(pk, **payload.validated_data)).data)


class UserPasswordView(WarehouseAPIView):
    permission_classes = [AdminAccess]

    def post(self, request, pk):
        payload = PasswordInput(data=request.data)
        payload.is_valid(raise_exception=True)
        accounts.reset_password(pk, **payload.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)


class UserDeactivateView(WarehouseAPIView):
    permission_classes = [AdminAccess]

    def post(self, request, pk):
        return Response(UserOutput(accounts.deactivate_user(pk)).data)
