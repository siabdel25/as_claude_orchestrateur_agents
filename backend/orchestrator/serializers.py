from decimal import Decimal

from django.utils.text import slugify
from rest_framework import serializers

from . import router
from .costs import mission_spent, money
from .models import (
    Agent,
    AIModel,
    Basket,
    BenchmarkRun,
    CallLog,
    Client,
    Domain,
    DomainModel,
    Mission,
    MissionStatus,
    SubTask,
)


class AIModelSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIModel
        fields = ["id", "name", "basket", "cost_in", "cost_out", "priority", "context_length", "vision", "active"]
        extra_kwargs = {"context_length": {"min_value": 512, "max_value": 1_048_576}}


class SubTaskSerializer(serializers.ModelSerializer):
    model_name = serializers.CharField(source="model.name", read_only=True, default=None)
    basket = serializers.CharField(source="model.basket", read_only=True, default=None)
    agent_slug = serializers.CharField(source="agent.slug", read_only=True, default=None)

    class Meta:
        model = SubTask
        fields = [
            "id", "mission", "position", "ref", "kind", "instruction", "acceptance", "depends_on", "sensitive",
            "inputs", "outputs", "model", "model_name", "basket", "agent", "agent_slug", "status", "result", "feedback",
            "error", "attempts",
            "tokens_in", "tokens_out", "cost_usd", "updated_at",
        ]
        read_only_fields = [
            "mission", "position", "ref", "depends_on", "status", "result", "feedback", "error", "attempts",
            "tokens_in", "tokens_out", "cost_usd", "updated_at",
        ]

    def validate_inputs(self, value):
        from .planning import clean_inputs

        return clean_inputs(value)

    def validate_outputs(self, value):
        from .planning import clean_outputs

        return clean_outputs(value)

    def validate(self, attrs):
        inst = self.instance
        if inst is not None and inst.mission.status != MissionStatus.PLANNED:
            raise serializers.ValidationError("Le plan ne peut plus être modifié : la mission n'est plus à valider.")
        sensitive = attrs.get("sensitive", inst.sensitive if inst else False)
        model = attrs.get("model", inst.model if inst else None)
        if sensitive and model is not None and model.basket == Basket.CLOUD:
            raise serializers.ValidationError({"model": "Une sous-tâche sensible ne peut pas partir vers le cloud."})
        if model is not None and not model.active:
            raise serializers.ValidationError({"model": "Ce modèle est désactivé."})
        kind = attrs.get("kind", inst.kind if inst else "")
        if model is not None and router.is_comfy(model) != router.is_media_kind(kind):
            raise serializers.ValidationError(
                {"model": "Les types image, vidéo et audio vont aux workflows ComfyUI, les autres aux modèles de texte."}
            )
        agent = attrs.get("agent", inst.agent if inst else None)
        if agent is not None and not agent.active:
            raise serializers.ValidationError({"agent": "Cet agent est désactivé."})
        return attrs


class MissionSerializer(serializers.ModelSerializer):
    subtasks = SubTaskSerializer(many=True, read_only=True)
    spent_usd = serializers.SerializerMethodField()
    client = serializers.SlugRelatedField(
        slug_field="slug", queryset=Client.objects.all(), required=False, allow_null=True
    )
    domain = serializers.SlugRelatedField(
        slug_field="slug", queryset=Domain.objects.filter(active=True), required=False, allow_null=True
    )
    domain_name = serializers.CharField(source="domain.name", read_only=True, default=None)
    client_name = serializers.CharField(source="client.name", read_only=True, default=None)

    class Meta:
        model = Mission
        fields = [
            "id", "prompt", "client", "client_name", "domain", "domain_name", "status", "plan", "error", "result",
            "budget_usd", "claude_cost", "spent_usd", "created_at", "updated_at", "subtasks",
        ]
        read_only_fields = ["status", "plan", "error", "result", "claude_cost", "created_at", "updated_at"]

    def get_spent_usd(self, obj):
        spent = getattr(obj, "spent", None)  # annoté par la vue liste
        return money(spent if spent is not None else mission_spent(obj))

    def validate_budget_usd(self, value):
        if value <= 0:
            raise serializers.ValidationError("Le budget doit être positif.")
        return value

    def validate_prompt(self, value):
        if self.instance is not None and value != self.instance.prompt:
            raise serializers.ValidationError("Le texte d'une mission ne peut plus être modifié après sa création.")
        return value

    def validate(self, attrs):
        if self.instance is not None:
            for field in ("client", "domain"):
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError({field: "Non modifiable après la création de la mission."})
        return attrs


PREVIEW = 160


class CallLogListSerializer(serializers.ModelSerializer):
    prompt_preview = serializers.SerializerMethodField()
    response_preview = serializers.SerializerMethodField()
    subtask_ref = serializers.CharField(source="subtask.ref", read_only=True, default=None)

    class Meta:
        model = CallLog
        fields = [
            "id", "created_at", "mission", "subtask", "subtask_ref", "role", "model_name", "basket", "ok", "error",
            "tokens_in", "tokens_out", "cost_usd", "duration_ms", "verdict", "reviewed_model_name",
            "prompt_preview", "response_preview",
        ]

    def get_prompt_preview(self, obj):
        return obj.prompt[:PREVIEW]

    def get_response_preview(self, obj):
        return obj.response[:PREVIEW]


class CallLogSerializer(CallLogListSerializer):
    class Meta(CallLogListSerializer.Meta):
        fields = CallLogListSerializer.Meta.fields + ["system", "prompt", "response"]


class RoutingSerializer(serializers.Serializer):
    rules = serializers.DictField(child=serializers.ChoiceField(choices=Basket.choices))
    default = serializers.ChoiceField(choices=Basket.choices)
    fallback = serializers.ListField(child=serializers.ChoiceField(choices=Basket.choices), allow_empty=False)
    default_mission_usd = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0.01"))

    def validate_rules(self, value):
        clean = {}
        for kind, basket in value.items():
            k = kind.strip().lower()
            if not k or not k.replace("_", "").isalnum():
                raise serializers.ValidationError(f"Type invalide : '{kind}' (lettres, chiffres et _)")
            clean[k] = basket
        return clean

    def validate_fallback(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("Chaque panier ne peut apparaître qu'une fois.")
        return value


class AgentSerializer(serializers.ModelSerializer):
    default_model_name = serializers.CharField(source="default_model.name", read_only=True, default=None)

    class Meta:
        model = Agent
        fields = ["id", "slug", "description", "system_prompt", "kinds", "default_model", "default_model_name",
                  "active", "source", "updated_at"]
        read_only_fields = ["source", "updated_at"]

    def validate_kinds(self, value):
        if not isinstance(value, list) or not all(isinstance(k, str) for k in value):
            raise serializers.ValidationError("Liste de types attendue, ex. [\"tests\"].")
        clean = sorted({k.strip().lower() for k in value if k.strip()})
        for k in clean:
            if not k.replace("_", "").isalnum():
                raise serializers.ValidationError(f"Type invalide : '{k}' (lettres, chiffres et _)")
        return clean

    def validate(self, attrs):
        model = attrs.get("default_model", self.instance.default_model if self.instance else None)
        kinds = attrs.get("kinds", self.instance.kinds if self.instance else [])
        if model is not None and kinds:
            media = {router.is_media_kind(k) for k in kinds}
            if len(media) > 1:
                raise serializers.ValidationError({"kinds": "Un agent couvre soit des types média, soit des types texte."})
            if router.is_comfy(model) != media.pop():
                raise serializers.ValidationError({"default_model": "Modèle incompatible avec les types de l'agent."})
        return attrs


class ClientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = ["id", "slug", "name", "created_at"]
        read_only_fields = ["created_at"]
        extra_kwargs = {"slug": {"required": False}}  # déduit du nom s'il est absent


def clean_templates(value):
    """Modèles de mission d'un domaine : liste de {slug, name, prompt, description, inputs}, slugs uniques."""
    if not isinstance(value, list):
        raise serializers.ValidationError("Liste de modèles attendue.")
    clean, seen = [], set()
    for i, t in enumerate(value, 1):
        if not isinstance(t, dict):
            raise serializers.ValidationError(f"Modèle {i} : objet attendu.")
        name = str(t.get("name") or "").strip()
        prompt = str(t.get("prompt") or "").strip()
        if not name or not prompt:
            raise serializers.ValidationError(f"Modèle {i} : « name » et « prompt » sont obligatoires.")
        slug = str(t.get("slug") or "").strip() or slugify(name)
        if not slug or slug in seen:
            raise serializers.ValidationError(f"Modèle {i} : identifiant vide ou en double ({slug!r}).")
        seen.add(slug)
        clean.append({"slug": slug, "name": name, "prompt": prompt,
                      "description": str(t.get("description") or "").strip(),
                      "inputs": str(t.get("inputs") or "").strip()})
    return clean


class DomainSerializer(serializers.ModelSerializer):
    """Domaine avec ses modèles préférés : `preferred` = liste ordonnée d'identifiants de modèles."""

    preferred = serializers.ListField(child=serializers.IntegerField(), required=False, write_only=True)
    preferred_models = serializers.SerializerMethodField()
    agents = serializers.PrimaryKeyRelatedField(queryset=Agent.objects.all(), many=True, required=False)

    class Meta:
        model = Domain
        fields = ["id", "slug", "name", "description", "agents", "rules", "cloud_allowed", "templates", "active",
                  "preferred", "preferred_models", "source", "updated_at"]
        read_only_fields = ["source", "updated_at"]

    def get_preferred_models(self, obj):
        return [{"id": p.model_id, "name": p.model.name, "basket": p.model.basket, "rank": p.rank}
                for p in obj.preferred.select_related("model")]

    def to_representation(self, obj):
        data = super().to_representation(obj)
        data["preferred"] = [p.model_id for p in obj.preferred.all()]
        return data

    def validate_rules(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Dictionnaire type -> panier attendu.")
        clean = {}
        for kind, basket in value.items():
            k = str(kind).strip().lower()
            if not k or not k.replace("_", "").isalnum():
                raise serializers.ValidationError(f"Type invalide : '{kind}'")
            if basket not in Basket.values:
                raise serializers.ValidationError(f"Panier inconnu pour '{k}' : {basket}")
            clean[k] = basket
        return clean

    def validate_templates(self, value):
        return clean_templates(value)

    def validate_preferred(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("Un modèle ne peut apparaître qu'une fois.")
        found = set(AIModel.objects.filter(pk__in=value).values_list("pk", flat=True))
        missing = [v for v in value if v not in found]
        if missing:
            raise serializers.ValidationError(f"Modèles inconnus : {missing}")
        return value

    def _save_preferred(self, domain, ids):
        if ids is None:
            return
        domain.preferred.all().delete()
        DomainModel.objects.bulk_create(DomainModel(domain=domain, model_id=m, rank=i) for i, m in enumerate(ids))

    def create(self, validated):
        ids = validated.pop("preferred", None)
        domain = super().create(validated)
        self._save_preferred(domain, ids)
        return domain

    def update(self, instance, validated):
        ids = validated.pop("preferred", None)
        domain = super().update(instance, validated)
        self._save_preferred(domain, ids)
        return domain


class BenchmarkRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = BenchmarkRun
        fields = ["id", "domain", "case", "mission", "ok", "score", "cost_usd", "duration_s", "corrections", "review",
                  "fixed_plan", "config", "details", "error", "created_at"]
