from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .api import (
    AgentViewSet,
    AIModelViewSet,
    CallLogViewSet,
    DashboardView,
    MissionViewSet,
    RoutingView,
    StatsView,
    SubTaskViewSet,
)

router = DefaultRouter()
router.register("missions", MissionViewSet)
router.register("subtasks", SubTaskViewSet)
router.register("models", AIModelViewSet)
router.register("calls", CallLogViewSet)
router.register("agents", AgentViewSet)

urlpatterns = [
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("stats/", StatsView.as_view(), name="stats"),
    path("routing/", RoutingView.as_view(), name="routing"),
    path("", include(router.urls)),
]
