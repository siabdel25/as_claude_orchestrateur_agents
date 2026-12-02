from django.db import transaction
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from . import dashboard, notify, services, tasks
from .models import AIModel, Mission, MissionStatus, SubTask, SubTaskStatus
from .serializers import AIModelSerializer, MissionSerializer, SubTaskSerializer


class MissionViewSet(viewsets.ModelViewSet):
    queryset = Mission.objects.prefetch_related("subtasks__model").order_by("-created_at")
    serializer_class = MissionSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def perform_create(self, serializer):
        m = serializer.save()
        transaction.on_commit(lambda: tasks.plan_mission.delay(m.pk))

    @action(detail=True, methods=["post"])
    def run(self, request, pk=None):
        """Valide le plan et lance l'exécution."""
        m = self.get_object()
        try:
            services.start_mission(m)
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_409_CONFLICT)
        pending = list(m.subtasks.filter(status=SubTaskStatus.PENDING).select_related("model"))
        transaction.on_commit(lambda: [tasks.dispatch(st) for st in pending])
        return Response({"status": MissionStatus.RUNNING, "dispatched": len(pending)})

    @action(detail=True, methods=["post"])
    def replan(self, request, pk=None):
        """Redemande un plan à Claude (mission non lancée uniquement)."""
        m = self.get_object()
        if m.status not in (MissionStatus.PLANNED, MissionStatus.FAILED, MissionStatus.DRAFT):
            return Response({"detail": "Mission déjà lancée"}, status=status.HTTP_409_CONFLICT)
        transaction.on_commit(lambda: tasks.plan_mission.delay(m.pk))
        return Response({"status": MissionStatus.PLANNING}, status=status.HTTP_202_ACCEPTED)


class SubTaskViewSet(mixins.RetrieveModelMixin, mixins.UpdateModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """PATCH pour forcer un modèle ou modifier une consigne avant validation du plan."""

    queryset = SubTask.objects.select_related("model", "mission")
    serializer_class = SubTaskSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def perform_update(self, serializer):
        st = serializer.save()
        notify.push_subtask(st.pk)

    def get_queryset(self):
        qs = super().get_queryset()
        mission = self.request.query_params.get("mission")
        return qs.filter(mission_id=mission) if mission else qs


class AIModelViewSet(viewsets.ModelViewSet):
    """Gestion des paniers de modèles depuis l'interface."""

    queryset = AIModel.objects.all()
    serializer_class = AIModelSerializer


class DashboardView(APIView):
    def get(self, request):
        return Response(dashboard.dashboard())
