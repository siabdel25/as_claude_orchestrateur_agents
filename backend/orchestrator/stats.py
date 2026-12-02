"""Indicateurs calculés sur le journal des appels, pour ajuster le routage.

Un modèle local souvent renvoyé en correction coûte plus en relecture Claude qu'il ne fait gagner.
"""
from datetime import timedelta

from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone

from .costs import money
from .models import CallLog, CallRole

WINDOWS = {"24h": timedelta(hours=24), "30d": timedelta(days=30)}


def _dec(v):
    return money(v)


def window_stats(since):
    logs = CallLog.objects.filter(created_at__gte=since)

    by_basket = [
        {
            "basket": r["basket"],
            "calls": r["calls"],
            "errors": r["errors"],
            "cost_usd": _dec(r["cost"]),
            "tokens_in": r["tin"] or 0,
            "tokens_out": r["tout"] or 0,
            "avg_ms": round(r["avg_ms"] or 0),
        }
        for r in logs.values("basket")
        .annotate(calls=Count("id"), errors=Count("id", filter=Q(ok=False)), cost=Sum("cost_usd"),
                  tin=Sum("tokens_in"), tout=Sum("tokens_out"), avg_ms=Avg("duration_ms"))
        .order_by("basket")
    ]

    by_role = {
        r["role"]: {"calls": r["calls"], "cost_usd": _dec(r["cost"])}
        for r in logs.values("role").annotate(calls=Count("id"), cost=Sum("cost_usd"))
    }

    reviews = {
        r["reviewed_model_name"]: r
        for r in logs.filter(role=CallRole.REVIEW, ok=True)
        .exclude(reviewed_model_name="")
        .values("reviewed_model_name")
        .annotate(reviews=Count("id"), redo=Count("id", filter=Q(verdict__in=["redo", "takeover"])))
    }

    by_model = []
    for r in (
        logs.filter(role__in=[CallRole.EXEC, CallRole.TAKEOVER])
        .values("model_name", "basket")
        .annotate(calls=Count("id"), errors=Count("id", filter=Q(ok=False)), cost=Sum("cost_usd"),
                  avg_ms=Avg("duration_ms"))
        .order_by("basket", "model_name")
    ):
        rv = reviews.get(r["model_name"], {})
        n = rv.get("reviews", 0)
        by_model.append(
            {
                "model": r["model_name"],
                "basket": r["basket"],
                "calls": r["calls"],
                "errors": r["errors"],
                "error_rate": round(r["errors"] / r["calls"], 3) if r["calls"] else 0,
                "avg_ms": round(r["avg_ms"] or 0),
                "cost_usd": _dec(r["cost"]),
                "reviews": n,
                "redo_rate": round(rv.get("redo", 0) / n, 3) if n else None,
            }
        )

    total = logs.aggregate(s=Sum("cost_usd"), n=Count("id"))
    return {
        "total_cost_usd": _dec(total["s"]),
        "calls": total["n"],
        "by_basket": by_basket,
        "by_role": by_role,
        "by_model": by_model,
    }


def stats():
    now = timezone.now()
    return {name: window_stats(now - delta) for name, delta in WINDOWS.items()}
