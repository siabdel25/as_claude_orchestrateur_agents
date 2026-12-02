from decimal import Decimal

from rest_framework import serializers

from .costs import mission_spent, money
from .models import AIModel, Basket, CallLog, Mission, MissionStatus, SubTask


class AIModelSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIModel
        fields = ["id", "name", "basket", "cost_in", "cost_out", "priority", "context_length", "active"]
        extra_kwargs = {"context_length": {"min_value": 512, "max_value": 1_048_576}}


class SubTaskSerializer(serializers.ModelSerializer):
    model_name = serializers.CharField(source="model.name", read_only=True, default=None)
    basket = serializers.CharField(source="model.basket", read_only=True, default=None)

    class Meta:
        model = SubTask
        fields = [
            "id", "mission", "position", "ref", "kind", "instruction", "acceptance", "depends_on", "sensitive",
            "model", "model_name", "basket", "status", "result", "feedback", "error", "attempts",
            "tokens_in", "tokens_out", "cost_usd", "updated_at",
        ]
        read_only_fields = [
            "mission", "position", "ref", "depends_on", "status", "result", "feedback", "error", "attempts",
            "tokens_in", "tokens_out", "cost_usd", "updated_at",
        ]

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
        return attrs


class MissionSerializer(serializers.ModelSerializer):
    subtasks = SubTaskSerializer(many=True, read_only=True)
    spent_usd = serializers.SerializerMethodField()

    class Meta:
        model = Mission
        fields = [
            "id", "prompt", "status", "plan", "error", "budget_usd", "claude_cost", "spent_usd",
            "created_at", "updated_at", "subtasks",
        ]
        read_only_fields = ["status", "plan", "error", "claude_cost", "created_at", "updated_at"]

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
