from django.urls import path

from . import views


urlpatterns = [
    path("auth/csrf/", views.CsrfView.as_view()),
    path("auth/login/", views.LoginView.as_view()),
    path("auth/logout/", views.LogoutView.as_view()),
    path("auth/me/", views.CurrentUserView.as_view()),
    path("warehouse/map/", views.MapView.as_view()),
    path("warehouse/locations/<str:code>/", views.LocationView.as_view()),
    path("warehouse/pallets/<int:pk>/", views.PalletView.as_view()),
    path("warehouse/load/", views.LoadView.as_view()),
    path("warehouse/unload/", views.UnloadView.as_view()),
    path("warehouse/shuttle/", views.ShuttleView.as_view()),
    path("warehouse/dashboard/", views.DashboardView.as_view()),
    path("users/", views.UserListView.as_view()),
    path("users/<int:pk>/role/", views.UserRoleView.as_view()),
    path("users/<int:pk>/password/", views.UserPasswordView.as_view()),
    path("users/<int:pk>/deactivate/", views.UserDeactivateView.as_view()),
]
