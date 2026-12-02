from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .api import (
    AgentViewSet,
    AIModelViewSet,
    BenchmarkRunViewSet,
    CallLogViewSet,
    ClientViewSet,
    DashboardView,
    DomainViewSet,
    MissionViewSet,
    RoutingView,
    StatsView,
    SubTaskViewSet,
)
from .auth_api import CsrfView, LoginView, LogoutView, MeView, TokenView

router = DefaultRouter()
router.register("missions", MissionViewSet)
router.register("subtasks", SubTaskViewSet)
router.register("models", AIModelViewSet)
router.register("calls", CallLogViewSet)
router.register("agents", AgentViewSet)
router.register("clients", ClientViewSet)
router.register("domains", DomainViewSet)
router.register("benchmarks", BenchmarkRunViewSet)

urlpatterns = [
    path("auth/csrf/", CsrfView.as_view(), name="auth-csrf"),
    path("auth/me/", MeView.as_view(), name="auth-me"),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/token/", TokenView.as_view(), name="auth-token"),
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("stats/", StatsView.as_view(), name="stats"),
    path("routing/", RoutingView.as_view(), name="routing"),
    path("", include(router.urls)),
]
