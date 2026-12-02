from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .api import AIModelViewSet, MissionViewSet, SubTaskViewSet

router = DefaultRouter()
router.register("missions", MissionViewSet)
router.register("subtasks", SubTaskViewSet)
router.register("models", AIModelViewSet)

urlpatterns = [path("", include(router.urls))]
