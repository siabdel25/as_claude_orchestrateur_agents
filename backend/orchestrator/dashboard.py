"""Indicateurs du tableau de bord : missions, dépenses du jour par panier, état du GPU."""
from decimal import Decimal

import httpx
from django.conf import settings
from django.db.models import Count, Sum
from django.utils import timezone

from .costs import mission_spent
from .models import Basket, Mission, MissionStatus, SubTask

ACTIVE = [MissionStatus.PLANNING, MissionStatus.PLANNED, MissionStatus.RUNNING]


def ollama_base():
    url = settings.OLLAMA_URL.rstrip("/")
    return url[:-3] if url.endswith("/v1") else url


def gpu_state():
    """Modèles chargés par Ollama et VRAM occupée (via /api/ps). Le cahier prévoit ComfyUI en semaine 4."""
    state = {"vram_total_mb": settings.GPU_VRAM_MB, "vram_used_mb": 0, "loaded": [], "ollama": "ok"}
    try:
        r = httpx.get(f"{ollama_base()}/api/ps", timeout=2.0)
        r.raise_for_status()
        models = r.json().get("models") or []
    except (httpx.HTTPError, ValueError):
        state["ollama"] = "unreachable"
        return state
    for m in models:
        vram = int(m.get("size_vram") or 0) // (1024 * 1024)
        state["loaded"].append({"name": m.get("name") or m.get("model"), "vram_mb": vram, "expires_at": m.get("expires_at")})
        state["vram_used_mb"] += vram
    return state


def spent_today():
    """Dépense des missions créées aujourd'hui, par panier. (Le journal d'appels de la semaine 3 affinera.)"""
    today = timezone.localdate()
    missions = Mission.objects.filter(created_at__date=today)
    by_basket = {b.value: Decimal(0) for b in Basket}
    by_basket[Basket.CLAUDE] += missions.aggregate(s=Sum("claude_cost"))["s"] or Decimal(0)
    rows = (
        SubTask.objects.filter(mission__in=missions, model__isnull=False)
        .values("model__basket")
        .annotate(s=Sum("cost_usd"))
    )
    for row in rows:
        by_basket[row["model__basket"]] += row["s"] or Decimal(0)
    total = sum(by_basket.values(), Decimal(0))
    return {k: str(v) for k, v in by_basket.items()} | {"total": str(total)}


def dashboard():
    counts = dict(Mission.objects.values_list("status").annotate(n=Count("id")).values_list("status", "n"))
    active = [
        {"id": m.pk, "prompt": m.prompt[:200], "status": m.status, "spent_usd": str(mission_spent(m)),
         "budget_usd": str(m.budget_usd), "subtasks": m.subtasks.count(),
         "done": m.subtasks.filter(status="done").count()}
        for m in Mission.objects.filter(status__in=ACTIVE).prefetch_related("subtasks")[:20]
    ]
    return {"counts": counts, "active": active, "spent_today": spent_today(), "gpu": gpu_state()}
