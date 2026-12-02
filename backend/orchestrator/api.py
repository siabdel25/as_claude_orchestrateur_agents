import csv
import io
import json
import os

from django.conf import settings
from django.conf import settings as dj_settings
from django.db import transaction
from django.db.models import DecimalField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import FileResponse, Http404, StreamingHttpResponse
from django.utils import timezone
from django.utils.text import slugify
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from . import artifacts, dashboard, missionfiles, notify, routing_config, services, stats, tasks
from .models import Agent, AIModel, BenchmarkRun, CallLog, Client, Domain, Mission, MissionStatus, SubTask, SubTaskStatus
from .permissions import ClientPermission, IsAdminOrReadOnly, is_admin
from .serializers import (
    AgentSerializer,
    AIModelSerializer,
    BenchmarkRunSerializer,
    CallLogListSerializer,
    CallLogSerializer,
    ClientSerializer,
    DomainSerializer,
    MissionSerializer,
    RoutingSerializer,
    SubTaskSerializer,
)


class ConfigWriteError(APIException):
    status_code = 500
    default_detail = "Impossible d'écrire le fichier de routage."


def _spent_subquery():
    calls = (
        CallLog.objects.filter(mission=OuterRef("pk")).values("mission").annotate(s=Sum("cost_usd")).values("s")
    )
    return Coalesce(Subquery(calls), Value(0), output_field=DecimalField(max_digits=12, decimal_places=6))


UPLOAD_STATUSES = (MissionStatus.DRAFT, MissionStatus.PLANNED, MissionStatus.FAILED)


def save_uploads(mission, uploaded):
    """Enregistre des fichiers dans input/ (nom nettoyé, jamais d'écrasement). Lève ValueError si un fichier est trop gros."""
    limit = dj_settings.MAX_UPLOAD_MB * 1024 * 1024
    for f in uploaded:
        if f.size > limit:
            raise ValueError(f"{f.name} dépasse {dj_settings.MAX_UPLOAD_MB} Mo")
    saved = []
    target_dir = artifacts.area(mission.pk, "input")
    for f in uploaded:
        target = artifacts.unique_name(target_dir, f.name)
        with open(target, "wb") as out:
            for chunk in f.chunks():
                out.write(chunk)
        saved.append(str(target.relative_to(artifacts.mission_dir(mission.pk))))
    return saved


def default_client():
    client, _ = Client.objects.get_or_create(slug="default", defaults={"name": "Par défaut"})
    return client


class MissionViewSet(viewsets.ModelViewSet):
    """Missions. Création en JSON, ou en multipart avec des fichiers joints (champ `files`, plusieurs autorisés)."""

    queryset = Mission.objects.prefetch_related("subtasks__model", "subtasks__agent").select_related("client", "domain")
    serializer_class = MissionSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        qs = super().get_queryset().annotate(spent=_spent_subquery()).order_by("-created_at")
        return qs if is_admin(self.request.user) else qs.filter(owner=self.request.user)

    def create(self, request, *args, **kwargs):
        uploaded = request.FILES.getlist("files")
        data = {k: v for k, v in request.data.items() if k != "files"}
        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        extra = {}
        if "budget_usd" not in data:
            extra["budget_usd"] = routing_config.read()["budget"]["default_mission_usd"]
        if not serializer.validated_data.get("client"):
            extra["client"] = default_client()
        extra["owner"] = request.user
        try:
            with transaction.atomic():
                m = serializer.save(**extra)
                save_uploads(m, uploaded)
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        transaction.on_commit(lambda: tasks.plan_mission.delay(m.pk))
        return Response(self.get_serializer(m).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="files/upload")
    def upload(self, request, pk=None):
        """Ajoute des fichiers d'entrée (avant lancement) ; redemandez un plan pour qu'ils soient pris en compte."""
        m = self.get_object()
        if m.status not in UPLOAD_STATUSES:
            return Response({"detail": "Mission déjà lancée : fichiers non modifiables"}, status=status.HTTP_409_CONFLICT)
        uploaded = request.FILES.getlist("files")
        if not uploaded:
            return Response({"detail": "Aucun fichier (champ « files »)"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            saved = save_uploads(m, uploaded)
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"saved": saved}, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"], url_path="files/zip")
    def zip(self, request, pk=None):
        """Archive zip des livrables (output/), ou d'une autre zone (?area=input|work)."""
        m = self.get_object()
        area = request.query_params.get("area", "output")
        if area not in artifacts.AREAS:
            return Response({"detail": "Zone inconnue"}, status=status.HTTP_400_BAD_REQUEST)
        buf = missionfiles.zip_area(m.pk, area)
        return FileResponse(buf, as_attachment=True, filename=f"mission-{m.pk}-{area}.zip", content_type="application/zip")

    def perform_update(self, serializer):
        m = serializer.save()
        notify.push_mission(m.pk)

    @action(detail=True, methods=["post"])
    def run(self, request, pk=None):
        """Valide le plan et lance l'exécution."""
        m = self.get_object()
        try:
            services.start_mission(m)
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_409_CONFLICT)
        ready = len(services.ready_subtasks(m.pk))
        transaction.on_commit(lambda: tasks.advance(m.pk))
        return Response({"status": MissionStatus.RUNNING, "dispatched": ready})

    @action(detail=True, methods=["post"])
    def replan(self, request, pk=None):
        """Redemande un plan à Claude (mission non lancée uniquement)."""
        m = self.get_object()
        if m.status not in (MissionStatus.PLANNED, MissionStatus.FAILED, MissionStatus.DRAFT):
            return Response({"detail": "Mission déjà lancée"}, status=status.HTTP_409_CONFLICT)
        if m.status == MissionStatus.FAILED and m.subtasks.exclude(status=SubTaskStatus.PENDING).exists():
            return Response(
                {"detail": "Mission déjà exécutée : relancez plutôt les sous-tâches en échec."},
                status=status.HTTP_409_CONFLICT,
            )
        transaction.on_commit(lambda: tasks.plan_mission.delay(m.pk))
        return Response({"status": MissionStatus.PLANNING}, status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["get"])
    def files(self, request, pk=None):
        """Fichiers de la mission (input, work, output)."""
        m = self.get_object()
        return Response(artifacts.list_files(m.pk))

    @action(detail=True, methods=["get"], url_path="files/download")
    def download(self, request, pk=None):
        m = self.get_object()
        try:
            target = artifacts.safe_path(m.pk, request.query_params.get("path", ""))
        except artifacts.UnsafePath as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        if not target.is_file():
            raise Http404("Fichier introuvable")
        inline = request.query_params.get("inline") == "1"
        return FileResponse(open(target, "rb"), as_attachment=not inline, filename=target.name)

    @action(detail=True, methods=["post"])
    def retry_failed(self, request, pk=None):
        """Relance toutes les sous-tâches en échec ou bloquées par le budget (après l'avoir augmenté, par exemple)."""
        m = self.get_object()
        subtasks = list(m.subtasks.filter(status__in=services.RETRYABLE).select_related("model"))
        stages = [(st, services.retry_subtask(st)) for st in subtasks]
        transaction.on_commit(lambda: [tasks.relaunch(st, stage) for st, stage in stages])
        return Response({"retried": len(stages)})


class SubTaskViewSet(mixins.RetrieveModelMixin, mixins.UpdateModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """PATCH pour forcer un modèle ou modifier une consigne avant validation du plan."""

    queryset = SubTask.objects.select_related("model", "mission")
    serializer_class = SubTaskSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def perform_update(self, serializer):
        st = serializer.save()
        notify.push_subtask(st.pk)

    def get_queryset(self):
        qs = super().get_queryset()
        if not is_admin(self.request.user):
            qs = qs.filter(mission__owner=self.request.user)
        mission = self.request.query_params.get("mission")
        return qs.filter(mission_id=mission) if mission else qs

    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        st = self.get_object()
        try:
            stage = services.retry_subtask(st)
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_409_CONFLICT)
        transaction.on_commit(lambda: tasks.relaunch(st, stage))
        return Response({"stage": stage})


class AIModelViewSet(viewsets.ModelViewSet):
    """Gestion des paniers depuis l'interface. Chaque modification est réécrite dans routing.yaml."""

    queryset = AIModel.objects.all()
    serializer_class = AIModelSerializer
    permission_classes = [IsAdminOrReadOnly]

    def _export(self):
        try:
            routing_config.export_models()
        except OSError as e:
            raise ConfigWriteError(f"Impossible d'écrire {routing_config.path()} : {e.strerror}") from e

    @transaction.atomic
    def perform_create(self, serializer):
        serializer.save()
        self._export()

    @transaction.atomic
    def perform_update(self, serializer):
        serializer.save()
        self._export()

    @transaction.atomic
    def perform_destroy(self, instance):
        super().perform_destroy(instance)
        self._export()


class ClientViewSet(viewsets.ModelViewSet):
    queryset = Client.objects.all()
    serializer_class = ClientSerializer
    permission_classes = [ClientPermission]

    def perform_create(self, serializer):
        name = serializer.validated_data.get("name", "")
        serializer.save(slug=serializer.validated_data.get("slug") or slugify(name)[:80])


class DomainViewSet(viewsets.ModelViewSet):
    """Domaines métier : agents, modèles préférés (ordre), règles de routage et confidentialité."""

    queryset = Domain.objects.prefetch_related("agents", "preferred__model")
    serializer_class = DomainSerializer
    permission_classes = [IsAdminOrReadOnly]


class AgentViewSet(viewsets.ModelViewSet):
    """Bibliothèque d'agents (rôle, prompt système, types couverts, modèle préféré)."""

    queryset = Agent.objects.select_related("default_model")
    serializer_class = AgentSerializer
    permission_classes = [IsAdminOrReadOnly]


class RoutingView(APIView):
    """Règles de routage, ordre de repli et budget par défaut (lus et écrits dans routing.yaml)."""

    permission_classes = [IsAdminOrReadOnly]

    def _payload(self):
        cfg = routing_config.read()
        kinds = set(cfg["rules"]) | set(SubTask.objects.values_list("kind", flat=True).distinct()[:200])
        p = routing_config.path()
        return {
            "rules": cfg["rules"],
            "default": cfg["default"],
            "fallback": cfg["fallback"],
            "default_mission_usd": str(cfg["budget"]["default_mission_usd"]),
            "known_kinds": sorted(kinds),
            "file": p,
            "writable": os.access(os.path.dirname(os.path.abspath(p)), os.W_OK),
            "providers": {
                # Présence seulement : les clés ne quittent jamais le serveur.
                "anthropic": bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")),
                "openrouter": bool(settings.OPENROUTER_API_KEY),
                "ollama_url": settings.OLLAMA_URL,
            },
        }

    def get(self, request):
        return Response(self._payload())

    def put(self, request):
        ser = RoutingSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            routing_config.save(
                rules=d["rules"],
                default=d["default"],
                fallback=d["fallback"],
                budget={"default_mission_usd": d["default_mission_usd"]},
            )
        except routing_config.ConfigError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except OSError as e:
            raise ConfigWriteError(f"Impossible d'écrire {routing_config.path()} : {e.strerror}") from e
        return Response(self._payload())


class CallPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


EXPORT_FIELDS = [
    "id", "created_at", "mission_id", "subtask_id", "role", "model_name", "basket", "ok", "error", "tokens_in",
    "tokens_out", "cost_usd", "duration_ms", "verdict", "reviewed_model_name", "system", "prompt", "response",
]


class CallLogViewSet(viewsets.ReadOnlyModelViewSet):
    """Journal des appels : filtres ?mission= &subtask= &role= &basket= &ok= &q= ; export ?fmt=csv|jsonl."""

    queryset = CallLog.objects.select_related("subtask")
    pagination_class = CallPagination

    def get_serializer_class(self):
        return CallLogListSerializer if self.action == "list" else CallLogSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        if not is_admin(self.request.user):
            qs = qs.filter(mission__owner=self.request.user)
        p = self.request.query_params
        if p.get("mission"):
            qs = qs.filter(mission_id=p["mission"])
        if p.get("subtask"):
            qs = qs.filter(subtask_id=p["subtask"])
        if p.get("role"):
            qs = qs.filter(role=p["role"])
        if p.get("basket"):
            qs = qs.filter(basket=p["basket"])
        if p.get("ok") in ("true", "false"):
            qs = qs.filter(ok=p["ok"] == "true")
        if p.get("q"):
            q = p["q"]
            qs = qs.filter(pk__in=CallLog.objects.filter(model_name__icontains=q).values("pk")) | qs.filter(
                prompt__icontains=q
            )
        return qs.order_by("-created_at", "-id")

    @action(detail=False, methods=["get"], url_path="export")
    def export(self, request):
        fmt = request.query_params.get("fmt", "csv")
        if fmt not in ("csv", "jsonl"):
            return Response({"detail": "fmt doit valoir csv ou jsonl"}, status=status.HTTP_400_BAD_REQUEST)
        rows = self.get_queryset().values(*EXPORT_FIELDS).iterator(chunk_size=500)

        def as_text(v):
            return v.isoformat() if hasattr(v, "isoformat") else ("" if v is None else str(v))

        def gen_csv():
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(EXPORT_FIELDS)
            yield "﻿" + buf.getvalue()  # BOM : ouverture correcte dans un tableur
            for row in rows:
                buf.seek(0)
                buf.truncate(0)
                writer.writerow([as_text(row[f]) for f in EXPORT_FIELDS])
                yield buf.getvalue()

        def gen_jsonl():
            for row in rows:
                data = dict(row)
                data["created_at"] = as_text(data["created_at"])
                data["cost_usd"] = as_text(data["cost_usd"])
                yield json.dumps(data, ensure_ascii=False) + "\n"

        stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
        resp = StreamingHttpResponse(
            gen_csv() if fmt == "csv" else gen_jsonl(),
            content_type="text/csv; charset=utf-8" if fmt == "csv" else "application/x-ndjson; charset=utf-8",
        )
        resp["Content-Disposition"] = f'attachment; filename="journal-{stamp}.{fmt}"'
        return resp


class BenchmarkRunViewSet(viewsets.ReadOnlyModelViewSet):
    """Historique des missions de référence (?domain= &case=) : comparer avant / après un changement de modèle."""

    queryset = BenchmarkRun.objects.all()
    serializer_class = BenchmarkRunSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get("domain"):
            qs = qs.filter(domain=p["domain"])
        if p.get("case"):
            qs = qs.filter(case=p["case"])
        return qs[:200]


class DashboardView(APIView):
    def get(self, request):
        return Response(dashboard.dashboard(None if is_admin(request.user) else request.user))


class StatsView(APIView):
    def get(self, request):
        return Response(stats.stats())
