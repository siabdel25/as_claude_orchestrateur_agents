from rest_framework import serializers

from .costs import mission_spent
from .models import AIModel, Basket, Mission, MissionStatus, SubTask


class AIModelSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIModel
        fields = ["id", "name", "basket", "cost_in", "cost_out", "priority", "active"]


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
        return str(mission_spent(obj))

    def validate_budget_usd(self, value):
        if value <= 0:
            raise serializers.ValidationError("Le budget doit être positif.")
        return value
