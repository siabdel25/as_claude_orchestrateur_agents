from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .api import AIModelViewSet, DashboardView, MissionViewSet, SubTaskViewSet

router = DefaultRouter()
router.register("missions", MissionViewSet)
router.register("subtasks", SubTaskViewSet)
router.register("models", AIModelViewSet)

urlpatterns = [
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("", include(router.urls)),
]
