from decimal import Decimal

from django.conf import settings
from django.db import models


class Basket(models.TextChoices):
    CLAUDE = "claude", "Claude"
    CLOUD = "cloud", "Cloud économique (OpenRouter)"
    LOCAL = "local", "Local (Ollama / ComfyUI)"
    TOOL = "tool", "Outil (sans IA)"


class AIModel(models.Model):
    """Un modèle exécutant, rangé dans un panier. Coûts en $ par million de jetons."""

    name = models.CharField(max_length=150, unique=True)  # ex. qwen3.5:9b, deepseek/deepseek-v4.1-flash
    basket = models.CharField(max_length=10, choices=Basket.choices)
    cost_in = models.DecimalField(max_digits=10, decimal_places=4, default=Decimal("0"))
    cost_out = models.DecimalField(max_digits=10, decimal_places=4, default=Decimal("0"))
    priority = models.PositiveIntegerField(default=100, help_text="Plus petit = choisi en premier dans le panier")
    context_length = models.PositiveIntegerField(
        null=True, blank=True, help_text="Modèles locaux : taille du contexte (num_ctx). Vide = OLLAMA_NUM_CTX."
    )
    vision = models.BooleanField(default=False, help_text="Accepte des images (pages de PDF rendues en images)")
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["basket", "priority", "id"]

    def __str__(self):
        return f"{self.basket}:{self.name}"


class Client(models.Model):
    slug = models.SlugField(max_length=80, unique=True)
    name = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class MissionStatus(models.TextChoices):
    DRAFT = "draft", "Brouillon"
    PLANNING = "planning", "Planification"
    PLANNED = "planned", "Plan à valider"
    RUNNING = "running", "En cours"
    ASSEMBLING = "assembling", "Assemblage"
    DONE = "done", "Terminée"
    FAILED = "failed", "Échec"


class Mission(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="missions"
    )
    client = models.ForeignKey(Client, null=True, blank=True, on_delete=models.PROTECT, related_name="missions")
    domain = models.ForeignKey("Domain", null=True, blank=True, on_delete=models.PROTECT, related_name="missions")
    prompt = models.TextField()
    status = models.CharField(max_length=20, choices=MissionStatus.choices, default=MissionStatus.DRAFT)
    plan = models.JSONField(null=True, blank=True)
    error = models.TextField(blank=True)
    budget_usd = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("1"))
    result = models.TextField(blank=True)  # livrable final assemblé par Claude
    claude_cost = models.DecimalField(max_digits=10, decimal_places=6, default=Decimal("0"))  # plan + relectures
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Mission {self.pk} ({self.status})"


class Agent(models.Model):
    """Profil réutilisable : rôle, prompt système, types de sous-tâches couverts, modèle préféré.

    Format d'import / export compatible avec les fichiers `.claude/agents/*.md` de Claude Code
    (en-tête YAML `name`, `description`, `model` + corps = prompt système ; `kinds` en plus).
    """

    slug = models.SlugField(max_length=80, unique=True)
    description = models.CharField(max_length=255, blank=True)
    system_prompt = models.TextField()
    kinds = models.JSONField(default=list, blank=True)  # ex. ["tests"]
    default_model = models.ForeignKey(AIModel, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    active = models.BooleanField(default=True)
    source = models.CharField(max_length=255, blank=True)  # fichier d'origine si importé
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["slug"]

    def __str__(self):
        return self.slug


class Domain(models.Model):
    """Domaine métier : sa boîte à outils (agents, modèles préférés par panier, règles) prime sur routing.yaml."""

    slug = models.SlugField(max_length=80, unique=True)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    agents = models.ManyToManyField(Agent, blank=True, related_name="domains")
    rules = models.JSONField(default=dict, blank=True)  # type de sous-tâche -> panier (prime sur routing.yaml)
    cloud_allowed = models.BooleanField(
        default=True, help_text="Faux : aucune sous-tâche ni aucun fichier du domaine ne part vers OpenRouter"
    )
    templates = models.JSONField(
        default=list, blank=True,
        help_text="Modèles de mission prêts à l'emploi : [{slug, name, description, prompt, inputs}]",
    )
    active = models.BooleanField(default=True)
    source = models.CharField(max_length=255, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.slug


class DomainModel(models.Model):
    """Modèle préféré d'un domaine dans un panier (rang : plus petit = essayé en premier)."""

    domain = models.ForeignKey(Domain, on_delete=models.CASCADE, related_name="preferred")
    model = models.ForeignKey(AIModel, on_delete=models.CASCADE, related_name="domain_preferences")
    rank = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["domain", "rank", "id"]
        constraints = [models.UniqueConstraint(fields=["domain", "model"], name="unique_model_per_domain")]


class SubTaskStatus(models.TextChoices):
    PENDING = "pending", "En attente"
    QUEUED = "queued", "En file"
    RUNNING = "running", "En cours"
    TO_REVIEW = "to_review", "À relire"
    DONE = "done", "Validée"
    REJECTED = "rejected", "Rejetée"
    FAILED = "failed", "Échec"
    BUDGET_BLOCKED = "budget_blocked", "Bloquée (budget)"


TERMINAL_STATUSES = {SubTaskStatus.DONE, SubTaskStatus.REJECTED, SubTaskStatus.FAILED, SubTaskStatus.BUDGET_BLOCKED}


class SubTask(models.Model):
    mission = models.ForeignKey(Mission, related_name="subtasks", on_delete=models.CASCADE)
    position = models.PositiveIntegerField(default=0)
    ref = models.CharField(max_length=50)
    kind = models.CharField(max_length=50)  # tests, review, frontend, summary…
    instruction = models.TextField()
    acceptance = models.TextField(blank=True)  # critères de validation donnés par Claude
    depends_on = models.JSONField(default=list, blank=True)
    inputs = models.JSONField(default=list, blank=True)  # chemins de fichiers lus (input/…, work/…)
    outputs = models.JSONField(default=list, blank=True)  # noms des fichiers à produire dans work/<ref>/
    sensitive = models.BooleanField(default=False)
    model = models.ForeignKey(AIModel, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    agent = models.ForeignKey(Agent, null=True, blank=True, on_delete=models.SET_NULL, related_name="subtasks")
    status = models.CharField(max_length=20, choices=SubTaskStatus.choices, default=SubTaskStatus.PENDING)
    result = models.TextField(blank=True)
    feedback = models.TextField(blank=True)  # dernière correction demandée par Claude
    error = models.TextField(blank=True)
    attempts = models.PositiveIntegerField(default=0)  # nombre de "redo" demandés
    tokens_in = models.IntegerField(default=0)
    tokens_out = models.IntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=Decimal("0"))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["mission", "position", "id"]
        constraints = [models.UniqueConstraint(fields=["mission", "ref"], name="unique_ref_per_mission")]

    def __str__(self):
        return f"{self.ref} [{self.kind}] {self.status}"


class CallRole(models.TextChoices):
    PLAN = "plan", "Planification"
    EXEC = "exec", "Exécution"
    REVIEW = "review", "Relecture"
    TAKEOVER = "takeover", "Reprise par Claude"
    ASSEMBLE = "assemble", "Assemblage final"
    GRADE = "grade", "Notation (mission de référence)"


class CallLog(models.Model):
    """Trace de chaque appel à un modèle : prompt, réponse, jetons, coût, durée. Source de vérité des dépenses."""

    mission = models.ForeignKey(Mission, related_name="calls", on_delete=models.CASCADE)
    subtask = models.ForeignKey(SubTask, null=True, blank=True, related_name="calls", on_delete=models.CASCADE)
    role = models.CharField(max_length=20, choices=CallRole.choices)
    model = models.ForeignKey(AIModel, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    model_name = models.CharField(max_length=150)  # conservé même si le modèle est retiré du panier
    basket = models.CharField(max_length=10, choices=Basket.choices)
    system = models.TextField(blank=True)
    prompt = models.TextField()
    response = models.TextField(blank=True)
    ok = models.BooleanField(default=True)
    error = models.TextField(blank=True)
    tokens_in = models.IntegerField(default=0)
    tokens_out = models.IntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=Decimal("0"))
    duration_ms = models.IntegerField(default=0)
    verdict = models.CharField(max_length=10, blank=True)  # relecture : ok, redo, takeover
    reviewed_model_name = models.CharField(max_length=150, blank=True)  # relecture : modèle dont le travail est relu
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["basket", "created_at"]), models.Index(fields=["model_name", "created_at"])]

    def __str__(self):
        return f"{self.role} {self.model_name} ({'ok' if self.ok else 'échec'})"


class BenchmarkRun(models.Model):
    """Exécution d'une mission de référence : score, coût, durée, corrections, modèles utilisés (historique)."""

    domain = models.CharField(max_length=80)
    case = models.CharField(max_length=80)
    mission = models.ForeignKey(Mission, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    ok = models.BooleanField(default=False)
    score = models.FloatField(null=True, blank=True)  # 0 à 1 ; vide si la notation est impossible
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=Decimal("0"))
    duration_s = models.FloatField(default=0)
    corrections = models.PositiveIntegerField(default=0)
    review = models.BooleanField(default=True)  # relecture par Claude pendant l'exécution
    fixed_plan = models.BooleanField(default=True)
    config = models.JSONField(default=dict, blank=True)  # modèles utilisés par sous-tâche
    details = models.JSONField(default=dict, blank=True)  # écarts relevés par la notation
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.domain}/{self.case} {self.score}"
