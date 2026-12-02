"""Indicateurs du tableau de bord : missions, dépenses du jour par panier, état du GPU."""
from decimal import Decimal

import httpx
from django.conf import settings
from django.db.models import Count, Sum
from django.utils import timezone

from .connectors.ollama import base_url as ollama_base_url
from .costs import mission_spent, money
from .models import Basket, CallLog, Mission, MissionStatus

ACTIVE = [MissionStatus.PLANNING, MissionStatus.PLANNED, MissionStatus.RUNNING, MissionStatus.ASSEMBLING]


def gpu_state():
    """Modèles chargés par Ollama et VRAM occupée (via /api/ps). Le cahier prévoit ComfyUI en semaine 4."""
    state = {"vram_total_mb": settings.GPU_VRAM_MB, "vram_used_mb": 0, "loaded": [], "ollama": "ok"}
    try:
        r = httpx.get(f"{ollama_base_url()}/api/ps", timeout=2.0)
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


def comfy_state():
    """ComfyUI : désactivé, injoignable, ou VRAM vue par ComfyUI (/system_stats)."""
    if not settings.COMFY_URL:
        return {"status": "disabled"}
    try:
        r = httpx.get(f"{settings.COMFY_URL.rstrip('/')}/system_stats", timeout=2.0)
        r.raise_for_status()
        device = (r.json().get("devices") or [{}])[0]
    except (httpx.HTTPError, ValueError):
        return {"status": "unreachable"}
    total, free = int(device.get("vram_total") or 0), int(device.get("vram_free") or 0)
    return {"status": "ok", "vram_total_mb": total // 2**20, "vram_free_mb": free // 2**20}


def spent_today(user=None):
    """Dépense du jour par panier, d'après le journal des appels (depuis minuit, heure locale) ; `user` : ses missions."""
    start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    by_basket = {b.value: Decimal(0) for b in Basket}
    logs = CallLog.objects.filter(created_at__gte=start)
    if user is not None:
        logs = logs.filter(mission__owner=user)
    for row in logs.values("basket").annotate(s=Sum("cost_usd")):
        by_basket[row["basket"]] += row["s"] or Decimal(0)
    total = sum(by_basket.values(), Decimal(0))
    return {k: money(v) for k, v in by_basket.items()} | {"total": money(total)}


def dashboard(user=None):
    """Vue d'ensemble ; `user` (non administrateur) : limitée à ses missions. L'état du GPU est commun."""
    missions = Mission.objects.all() if user is None else Mission.objects.filter(owner=user)
    counts = dict(missions.values_list("status").annotate(n=Count("id")).values_list("status", "n"))
    active = [
        {"id": m.pk, "prompt": m.prompt[:200], "status": m.status, "spent_usd": money(mission_spent(m)),
         "budget_usd": str(m.budget_usd), "subtasks": m.subtasks.count(),
         "done": m.subtasks.filter(status="done").count()}
        for m in missions.filter(status__in=ACTIVE).prefetch_related("subtasks")[:20]
    ]
    gpu = gpu_state()
    gpu["comfy"] = comfy_state()
    return {"counts": counts, "active": active, "spent_today": spent_today(user), "gpu": gpu}
