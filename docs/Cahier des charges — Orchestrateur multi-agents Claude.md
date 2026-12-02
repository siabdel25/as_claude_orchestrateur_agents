# Cahier des charges — Orchestrateur multi-agents piloté par Claude

## 1. Contexte et vocabulaire

L'application reprend la stratégie présentée dans la slide : **Claude décide, des modèles locaux et cloud exécutent.** Elle tourne sur un PC fixe Debian 13, 24 Go de RAM, RTX 3060 12 Go.

- **Orchestrateur** : le « cerveau » qui comprend la demande, la découpe en sous-tâches, choisit l'exécutant, relit et assemble. Ici : Claude.
- **Harness** : l'enveloppe logicielle autour de l'orchestrateur — outils, routage vers les modèles, mémoire, journaux, sécurité, interface. C'est ce que l'on construit.

## 2. Objectifs

1. Réserver Claude aux tâches à forte valeur : découpage, architecture, arbitrage, relecture finale.
2. Déléguer le volume aux modèles locaux (Ollama) pour un coût nul hors électricité.
3. Utiliser OpenRouter pour ce que la carte ne peut pas porter (gros contextes, modèles spécialisés) à moindre coût que Claude.
4. Centraliser le tout dans une interface web unique, avec suivi des coûts et des tâches.

## 3. Architecture cible

- **Couche orchestration** : Claude via le Claude Agent SDK (ou Claude Code en mode headless). Il produit un plan structuré en JSON : liste de sous-tâches, type, exécutant suggéré, critères de validation.
- **Routeur** : service qui reçoit chaque sous-tâche et l'envoie vers la bonne voie selon des règles (type de tâche, taille du contexte, confidentialité, budget).
- **Exécutants** :
  - *Local Ollama* : Qwen3 8B / 14B pour tests unitaires, revue de style, extraction, résumés de logs, premiers jets de documentation.
  - *Cloud OpenRouter* : DeepSeek, GLM, Kimi, Gemini pour front-end, gros contextes, génération plus lourde. Interdit pour les données clients.
  - *Local ComfyUI* : image, vidéo (Wan 2.2 5B), musique (ACE-Step 1.5).
- **Boucle de validation** : chaque résultat revient à Claude, qui l'accepte, le renvoie avec correction, ou le reprend lui-même.
- **Persistance** : SQLite en développement et pour les tests rapides, PostgreSQL en production (tâches, historique, coûts) et dossier d'artefacts par projet.

### Les trois paniers de modèles

Le routeur classe chaque modèle dans un panier et choisit d'abord le moins coûteux capable de faire la tâche.

| Panier | Modèles | Rôle | Coût |
| --- | --- | --- | --- |
| 1 — Claude | Claude via Claude Code / Agent SDK | Décider, découper, arbitrer, relire | Le plus élevé, réservé au jugement |
| 2 — Cloud économique | Modèles OpenRouter choisis (DeepSeek, GLM, Kimi, Gemini…) | Gros contextes, front-end, tâches trop lourdes pour la carte | Faible, payé à l'usage |
| 3 — Local | Modèles Ollama (Qwen3 8B / 14B…) et ComfyUI | Volume, tâches répétitives, données sensibles | Gratuit hors électricité |

La liste des modèles de chaque panier est éditable dans l'interface et dans le fichier YAML du routeur. En cas d'échec, le routeur remonte d'un panier : local, puis cloud économique, puis Claude.

### Domaines métier

Chaque mission appartient à un client et à un domaine. Le domaine fixe la boîte à outils : Claude ne planifie qu'avec les agents et modèles de ce domaine.

Un domaine contient :

- ses agents spécialisés (rôle + prompt système) ;
- dans chaque panier, ses petits modèles légers spécialisés, classés par préférence ;
- ses règles de routage et de confidentialité, qui priment sur `routing.yaml` ;
- ses workflows (ComfyUI, extraction, etc.) et ses modèles de mission prêts à l'emploi.

| Domaine | Exemple de besoin | Panier local | Panier cloud | Règle clé |
| --- | --- | --- | --- | --- |
| Documents | Scanner et extraire des PDF clients | Modèle de vision et OCR léger (Ollama) | Modèle à grand contexte pour les gros dossiers | Données client : local uniquement |
| Visuels produits | Images produits pour un site e-commerce | ComfyUI : détourage, fond blanc, mise en scène | Génération d'images haut de gamme si besoin | Validation visuelle par Claude avant livraison |
| Code | Modules, tests, revue | Qwen3 8B / 14B | DeepSeek, GLM pour le front et les gros contextes | Relecture finale par Claude |

Le choix précis des modèles par domaine reste à arrêter et à tester sur la RTX 3060.

Modèles de données à ajouter : `Client`, `Domain` (lié aux agents, aux modèles par panier avec un ordre de préférence, et aux règles), et un champ `domain` sur `Mission`. Dans l'interface : un sélecteur client et domaine à la création de mission, et une page de gestion des domaines.

### Entrées et sorties de fichiers

Chaque mission a son propre espace de travail sur disque, que le harness lit et écrit à la place des agents.

- **Portes d'entrée** : interface web (texte + dépôt de fichiers), commande `run_mission` dans le terminal (avec `--input <dossier>`), API DRF.
- **Arborescence par mission** : `artifacts/<client>/<mission_id>/input/` (fichiers fournis), `work/` (fichiers intermédiaires des sous-tâches), `output/` (livrables validés par Claude).
- **Lecture** : le harness convertit les fichiers avant de les passer aux modèles — PDF en texte ou en images de pages pour un modèle de vision, images transmises telles quelles, gros documents découpés en morceaux.
- **Écriture** : un agent renvoie son résultat en JSON avec, si besoin, une liste de fichiers à créer ; le harness les écrit dans `work/`, jamais en dehors de l'espace de la mission.
- **Plan** : chaque sous-tâche indique ses fichiers d'entrée et de sortie attendus, pour que Claude puisse les relier entre sous-tâches.
- **Interface** : la vue mission liste les fichiers d'entrée et de sortie, avec aperçu et téléchargement ; le livrable final peut être récupéré en archive zip.
- **Sécurité** : chemins vérifiés (pas de sortie du dossier de mission), fichiers clients jamais envoyés au panier cloud quand le domaine l'interdit.

### Découverte et installation des modèles locaux

Claude propose, l'utilisateur décide : aucun modèle n'est téléchargé sans un clic de validation.

1. Sur la page d'un domaine, l'utilisateur décrit le besoin (ex. « OCR de factures PDF »).
2. Le harness interroge l'API Hugging Face (modèles open weight au format GGUF) et la bibliothèque Ollama, filtrés par tâche, licence, taille et famille de modèles (Qwen, Llama, Mistral, Gemma…). Chaque domaine a ses familles préférées, réglables dans l'interface : leurs modèles sont classés en premier.
3. Filtre matériel : seuls les modèles et quantifications qui tiennent dans 12 Go de VRAM sont gardés, avec une marge pour le contexte.
4. Claude classe une courte liste de 3 à 5 modèles avec, pour chacun : usage, taille, quantification, licence, et pourquoi il convient au domaine.
5. L'utilisateur clique sur **Télécharger** : le harness lance le téléchargement via l'API d'Ollama (`ollama pull`, ou `hf.co/<dépôt>:<quantification>` pour un GGUF Hugging Face), avec une barre de progression.
6. Une fois installé, le modèle est ajouté au panier local du domaine, désactivé ; l'utilisateur l'active après un test rapide.

Un seul serveur local, Ollama : pas de LM Studio en parallèle, pour ne pas partager les 12 Go de VRAM entre deux serveurs. La page des paniers permet aussi de supprimer un modèle et affiche l'espace disque utilisé.

### Outils classiques (sans modèle d'IA)

Une sous-tâche n'a pas toujours besoin d'un modèle : quand un outil Python ou système fait le travail, il passe en premier, avant même le panier local. C'est plus rapide, gratuit et sans erreur d'interprétation.

| Domaine | Tâche | Outils possibles |
| --- | --- | --- |
| Documents | Extraire le texte d'un PDF natif | PyMuPDF, pdfplumber |
| Documents | OCR d'un PDF scanné | OCRmyPDF, Tesseract |
| Documents | Tableaux et mise en page | Docling, Camelot |
| Visuels produits | Détourage, fond blanc | rembg, Pillow |
| Visuels produits | Redimensionner, convertir, filigrane | Pillow, ImageMagick |
| Vidéo | Découpe, conversion, extraction d'images | ffmpeg |
| Code | Format, lint, tests | ruff, black, pytest |

Fonctionnement :

- Chaque outil est déclaré comme exécutant de type **outil** : une fonction Python avec ses entrées, sorties et le type de tâche couvert.
- Il est rattaché à un ou plusieurs domaines, comme les agents et les modèles.
- Claude voit la liste des outils du domaine quand il planifie, et les choisit en priorité pour les étapes mécaniques ; un modèle intervient seulement là où il faut comprendre ou rédiger.
- Ordre de préférence du routeur : outil, puis local, puis cloud économique, puis Claude.
- La découverte fonctionne comme pour les modèles : Claude peut suggérer un paquet Python adapté, et l'utilisateur valide son installation.

### Paniers recommandés par domaine (décembre 2026)

Pour une RTX 3060 12 Go, avec une colonne pour un poste à 16–24 Go. À tester sur les missions de référence avant activation ; vérifier la licence de chaque modèle avant un usage client.

| Domaine | Outils classiques | Local 12 Go — déjà installé | Local 12 Go — à installer | Si plus de VRAM | Cloud économique |
| --- | --- | --- | --- | --- | --- |
| Documents (PDF, OCR) | PyMuPDF, pdfplumber, OCRmyPDF, Docling | glm-ocr (extraction JSON), PaddleOCR-VL 1.6, minicpm-v4.5 (pages complexes) | — | MinerU2.5-Pro, Chandra OCR 2 pour les scans difficiles | Modèle à grand contexte pour les gros dossiers, hors données sensibles |
| Recherche dans les documents | — | bge-m3 (embedding multilingue, à garder) | — | — | — |
| Texte général, résumés | — | qwen3.5:9b (remplace Qwen3 8B), ministral-3 3b / 8b / 14b, minicpm5-2b, mimo-distill:9b (raisonnement) | — | — | DeepSeek, GLM |
| Code | ruff, black, pytest | qwen2.5-coder:14b (principal), qwen2.5-coder:3b (tâches rapides), gemma4:12b | — | qwen3-coder:30b (19 Go, contexte 256K), devstral:24b | DeepSeek, GLM |
| Visuels produits (image) | rembg, Pillow, ImageMagick | — | ComfyUI : Z-Image-Turbo 6B ou FLUX.2 \[klein\] 4B (usage commercial) | Qwen Image Edit pour retoucher et combiner des photos produits | Génération haut de gamme si besoin |
| Vidéo | ffmpeg | — | ComfyUI : Wan 2.2 TI2V 5B (Apache 2.0, \~720p, plusieurs minutes par clip) | Wan 2.2 14B, LTX-2.5, HunyuanVideo 1.5 | Génération vidéo à la demande |

Nettoyage conseillé : un seul modèle d'embedding suffit ; Qwen3-Embedding:0.6b et embeddinggemma peuvent être supprimés si bge-m3 donne satisfaction.

Points de vigilance : un seul gros modèle à la fois sur la carte ; certains modèles ont des soucis d'appel d'outils dans Ollama, à valider sur les tests ; les classements évoluent vite, à revoir chaque trimestre.

Sources : [vdf.ai — OCR local](https://vdf.ai/blog/best-local-ocr-models/), [Refusal Rate — modèles de vision Ollama](https://refusalrate.com/ollama-vision-models), [PromptQuorum — vision locale](https://www.promptquorum.com/power-local-llm/local-vision-models-llava-ollama-2026), [andrew.ooo — OCR](https://andrew.ooo/answers/best-open-source-ocr-models-2026-ranked/), [PromptQuorum — code 12 Go](https://www.promptquorum.com/prompt-bites/best-local-llm-coding-12gb-vram), [LocalAIMaster — code 12 Go](https://localaimaster.com/vram/best-coding-llm-12gb-vram), [Morph — modèles Ollama](https://www.morphllm.com/best-ollama-models), [haimaker — paliers de VRAM](https://haimaker.ai/blog/ollama-coding-models-by-nvidia-rtx-vram/), [vdf.ai — image locale](https://vdf.ai/blog/best-local-image-generation-models/), [Best Free Web Resources — image](https://www.bestfreewebresources.com/best-local-image-generation-models-2026), [vdf.ai — vidéo locale](https://vdf.ai/blog/best-local-video-generation-models/), [ossium — vidéo 8–24 Go](https://blog.ossium.in/what-s-the-best-open-source-ai-video-model-you-can-actually-run-8gb-24gb-vram), [ScriptByAI — vidéo](https://www.scriptbyai.com/best-open-ai-video-generation-models/).

## 4. Exigences fonctionnelles

- **F1 — Saisie d'une mission** : texte libre, pièces jointes, choix d'un dossier projet.
- **F2 — Planification** : Claude génère le plan ; l'utilisateur peut le valider ou le modifier avant exécution.
- **F3 — Routage** : règles éditables (fichier YAML) + possibilité de forcer un exécutant à la main.
- **F4 — Exécution parallèle** : file de tâches, une seule tâche GPU à la fois pour ne pas saturer les 12 Go.
- **F5 — Validation** : statut par sous-tâche (en attente, en cours, à relire, validée, rejetée).
- **F6 — Suivi des coûts** : jetons et dollars par voie (Claude, OpenRouter, local = 0), budget plafond par mission.
- **F7 — Journal** : trace complète des prompts et réponses, consultable et exportable.
- **F8 — Bibliothèque d'agents** : profils réutilisables (rôle, modèle, prompt système), compatibles avec le format `.claude/agents/*.md`.

## 5. Interface web

- **Tableau de bord** : missions en cours, état du GPU (VRAM, modèle chargé), dépenses du jour.
- **Vue mission** : plan sous forme d'arbre ou de kanban, flux en direct des réponses (WebSocket).
- **Vue agents** : création et édition des profils.
- **Vue réglages** : clés API, règles de routage, plafonds de budget.

## 6. Pile technique proposée

Alignée sur la stack habituelle d'Abdel.

| Couche | Choix |
| --- | --- |
| OS | Debian 13 (principal), Windows ponctuellement |
| Back-end | Python, Django + Django REST Framework pour les API |
| Tâches asynchrones | Celery + Redis (file des sous-tâches, une seule tâche GPU à la fois) |
| Base de données | SQLite en développement et tests, PostgreSQL en production (missions, tâches, historique, coûts) |
| Connecteurs | Claude Agent SDK ; client OpenAI-compatible commun à Ollama et OpenRouter |
| Front-end | Vue.js, Axios pour les appels API, Bootstrap pour le responsive |
| Temps réel | Django Channels (WebSocket) pour le flux des réponses |
| Déploiement | Docker Compose (django, celery, redis, postgres, front, ollama, comfyui), réseau local |

## 7. Exigences non fonctionnelles

- Sécurité : clés dans un fichier `.env`, jamais dans les journaux ; règle bloquante « données sensibles → local uniquement ».
- Robustesse : délai maximal et nouvelle tentative par sous-tâche, bascule vers une autre voie en cas d'échec.
- Observabilité : métriques simples (durée, coût, taux de rejet par modèle) pour ajuster le routage.

## 8. Plan de réalisation rapide

1. **Semaine 1 — Noyau** : API FastAPI, adaptateurs Claude / Ollama / OpenRouter, plan JSON, exécution séquentielle en ligne de commande.
2. **Semaine 2 — Interface** : tableau de bord et vue mission en Vue 3, flux temps réel.
3. **Semaine 3 — Routage et coûts** : règles YAML, budgets, journal.
4. **Semaine 4 — Extensions** : ComfyUI, bibliothèque d'agents, exécution parallèle.

### Priorités après la semaine 4

Objectif : un domaine qui marche de bout en bout avant d'en ouvrir d'autres.

1. **Priorité 1 — Domaine Documents (PDF)** : dépôt de PDF, outils classiques (PyMuPDF, OCRmyPDF), un modèle local pour comprendre et structurer, relecture par Claude, livrable dans `output/`.
2. **Priorité 2 — Sécurité et qualité** : authentification et missions de référence (ci-dessous).
3. **Priorité 3 — Domaines supplémentaires** : visuels produits avec ComfyUI, puis les autres.
4. **Plus tard** : découverte des modèles sur Hugging Face, exécution en parallèle avancée.

### Authentification

- Connexion par identifiant et mot de passe (authentification Django), obligatoire pour l'interface et l'API.
- Sessions pour l'interface Vue, jeton pour l'API et la ligne de commande.
- Accès aux missions limité à leur propriétaire ; administrateur pour les paniers, domaines et réglages.
- Interface accessible seulement en réseau local ; accès distant éventuel via VPN, jamais exposée directement sur Internet.

### Missions de référence (mesure de la qualité)

- Un petit jeu de missions types par domaine, avec des fichiers d'entrée fixes et le résultat attendu (ex. 5 factures PDF et les champs à extraire).
- Une commande `run_benchmark <domaine>` relance ces missions avec les modèles et outils choisis.
- Pour chaque exécution : score de qualité (comparaison au résultat attendu, notée par Claude quand c'est du texte libre), coût, durée, nombre de corrections demandées.
- Les résultats sont gardés pour comparer avant et après un changement de modèle ou de règle de routage.

## 9. Risques et points de vigilance

- Déléguer ne réduit pas le quota Claude en soi : cela déplace le volume. Le gain dépend de tâches bien cadrées.
- Un petit modèle local mal briefé coûte plus cher en relecture qu'il n'en fait gagner : soigner les prompts et les critères de validation.
- Les ponts communautaires (comme claude-ollama-agents) évoluent vite : isoler cette dépendance derrière l'adaptateur.
- Vérifier les conditions d'utilisation et la confidentialité de chaque fournisseur OpenRouter avant d'y envoyer du code.

## 10. Code de départ — semaine 1 (noyau)

Projet Django `harness`, une app `orchestrator`. Dépendances : `django djangorestframework celery redis anthropic openai pyyaml psycopg[binary]`.

### Modèles de données (`orchestrator/models.py`)

```python
from django.db import models

class Basket(models.TextChoices):
    CLAUDE = "claude", "Claude"
    CLOUD = "cloud", "Cloud économique (OpenRouter)"
    LOCAL = "local", "Local (Ollama)"

class AIModel(models.Model):
    name = models.CharField(max_length=100)          # ex. qwen3:8b
    basket = models.CharField(max_length=10, choices=Basket.choices)
    cost_in = models.DecimalField(max_digits=8, decimal_places=4, default=0)   # $ / M jetons
    cost_out = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    active = models.BooleanField(default=True)

class Mission(models.Model):
    prompt = models.TextField()
    status = models.CharField(max_length=20, default="draft")  # draft, planned, running, done
    plan = models.JSONField(null=True, blank=True)
    budget_usd = models.DecimalField(max_digits=8, decimal_places=2, default=1)
    created_at = models.DateTimeField(auto_now_add=True)

class SubTask(models.Model):
    mission = models.ForeignKey(Mission, related_name="subtasks", on_delete=models.CASCADE)
    kind = models.CharField(max_length=50)            # tests, review, frontend, summary…
    instruction = models.TextField()
    sensitive = models.BooleanField(default=False)
    model = models.ForeignKey(AIModel, null=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=20, default="pending")
    result = models.TextField(blank=True)
    tokens_in = models.IntegerField(default=0)
    tokens_out = models.IntegerField(default=0)
```

### Connecteurs (`orchestrator/connectors.py`)

```python
import os
from anthropic import Anthropic
from openai import OpenAI

claude = Anthropic()  # lit ANTHROPIC_API_KEY
ollama = OpenAI(base_url=os.getenv("OLLAMA_URL", "http://localhost:11434/v1"), api_key="ollama")
openrouter = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=os.getenv("OPENROUTER_API_KEY"))

def call(basket, model, system, prompt):
    if basket == "claude":
        r = claude.messages.create(model=model, max_tokens=4000, system=system,
                                   messages=[{"role": "user", "content": prompt}])
        return r.content[0].text, r.usage.input_tokens, r.usage.output_tokens
    client = ollama if basket == "local" else openrouter
    r = client.chat.completions.create(model=model, messages=[
        {"role": "system", "content": system}, {"role": "user", "content": prompt}])
    return r.choices[0].message.content, r.usage.prompt_tokens, r.usage.completion_tokens
```

### Routeur (`orchestrator/router.py` + `routing.yaml`)

```yaml
# routing.yaml
rules:
  tests: local
  review: local
  summary: local
  frontend: cloud
  big_context: cloud
default: local
fallback: [local, cloud, claude]
```

```python
import yaml
from .models import AIModel

RULES = yaml.safe_load(open("routing.yaml"))

def choose(subtask):
    basket = "local" if subtask.sensitive else RULES["rules"].get(subtask.kind, RULES["default"])
    return AIModel.objects.filter(basket=basket, active=True).first()

def next_basket(current):
    order = RULES["fallback"]
    i = order.index(current)
    return order[i + 1] if i + 1 < len(order) else None
```

### Tâches Celery (`orchestrator/tasks.py`)

```python
import json
from celery import shared_task
from .models import Mission, SubTask, AIModel
from .connectors import call
from .router import choose, next_basket

PLANNER = ("Tu es l'orchestrateur. Découpe la mission en sous-tâches. Réponds en JSON : "
           '[{"kind": "...", "instruction": "...", "sensitive": false}]')

@shared_task
def plan_mission(mission_id):
    m = Mission.objects.get(pk=mission_id)
    lead = AIModel.objects.get(basket="claude", active=True)
    text, _, _ = call("claude", lead.name, PLANNER, m.prompt)
    m.plan = json.loads(text)
    for t in m.plan:
        SubTask.objects.create(mission=m, **t)
    m.status = "planned"  # l'utilisateur valide dans l'interface
    m.save()

@shared_task(queue="gpu")  # worker gpu lancé avec --concurrency=1
def run_subtask(subtask_id):
    st = SubTask.objects.get(pk=subtask_id)
    model = st.model or choose(st)
    while model:
        try:
            st.result, st.tokens_in, st.tokens_out = call(model.basket, model.name, "", st.instruction)
            st.model, st.status = model, "to_review"
            break
        except Exception:
            nb = next_basket(model.basket)
            model = AIModel.objects.filter(basket=nb, active=True).first() if nb else None
    else:
        st.status = "failed"
    st.save()
```

À noter : les tâches cloud gagneront à tourner dans une file à part, sans limite de concurrence ; la relecture par Claude (`review_subtask`) et l'API DRF arrivent dans la partie suivante.

### Relecture par Claude (`orchestrator/tasks.py`, suite)

```python
REVIEWER = ("Tu relis le travail d'un agent. Réponds en JSON : "
            '{"verdict": "ok" | "redo" | "takeover", "feedback": "...", "final": "..."}')

@shared_task
def review_subtask(subtask_id):
    st = SubTask.objects.get(pk=subtask_id)
    lead = AIModel.objects.get(basket="claude", active=True)
    prompt = f"Consigne :\n{st.instruction}\n\nRésultat :\n{st.result}"
    text, _, _ = call("claude", lead.name, REVIEWER, prompt)
    r = json.loads(text)
    if r["verdict"] == "ok":
        st.status = "done"
    elif r["verdict"] == "redo":
        st.instruction += f"\n\nCorrection demandée : {r['feedback']}"
        st.status = "pending"
        st.save()
        return run_subtask.delay(st.id)
    else:  # Claude reprend lui-même
        st.result, st.model, st.status = r["final"], lead, "done"
    st.save()
```

Pour éviter une boucle infinie, ajouter un champ `attempts` sur `SubTask` et passer en `takeover` après deux `redo`.

### API DRF (`orchestrator/api.py`)

```python
from rest_framework import viewsets, serializers
from rest_framework.decorators import action
from rest_framework.response import Response
from .models import Mission, SubTask, AIModel
from .tasks import plan_mission, run_subtask

class SubTaskSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubTask
        fields = "__all__"

class MissionSerializer(serializers.ModelSerializer):
    subtasks = SubTaskSerializer(many=True, read_only=True)
    class Meta:
        model = Mission
        fields = "__all__"
        read_only_fields = ["status", "plan"]

class AIModelSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIModel
        fields = "__all__"

class MissionViewSet(viewsets.ModelViewSet):
    queryset = Mission.objects.all().order_by("-created_at")
    serializer_class = MissionSerializer

    def perform_create(self, serializer):
        m = serializer.save()
        plan_mission.delay(m.id)

    @action(detail=True, methods=["post"])
    def run(self, request, pk=None):
        m = self.get_object()
        m.status = "running"
        m.save()
        for st in m.subtasks.filter(status="pending"):
            run_subtask.delay(st.id)
        return Response({"status": "running"})

class SubTaskViewSet(viewsets.ModelViewSet):
    queryset = SubTask.objects.all()
    serializer_class = SubTaskSerializer  # PATCH pour forcer un modèle ou modifier une consigne

class AIModelViewSet(viewsets.ModelViewSet):
    queryset = AIModel.objects.all()
    serializer_class = AIModelSerializer  # gestion des paniers depuis l'interface
```

```python
# harness/urls.py
from rest_framework.routers import DefaultRouter
from orchestrator.api import MissionViewSet, SubTaskViewSet, AIModelViewSet

router = DefaultRouter()
router.register("missions", MissionViewSet)
router.register("subtasks", SubTaskViewSet)
router.register("models", AIModelViewSet)
urlpatterns = [path("api/", include(router.urls))]
```

### Enchaîner exécution et relecture

À la fin de `run_subtask`, quand le statut passe à `to_review`, appeler `review_subtask.delay(st.id)`. Lancer deux workers :

```bash
celery -A harness worker -Q gpu --concurrency=1      # tâches locales, une à la fois
celery -A harness worker -Q celery --concurrency=4   # Claude et OpenRouter
```

## 11. Code de départ — semaine 2 (interface web)

Projet Vue 3 + Vite dans `web/`. Dépendances : `vue-router axios bootstrap`. Trois vues : tableau de bord, mission, paniers de modèles.

### Client API (`web/src/api.js`)

```javascript
import axios from "axios";

const api = axios.create({ baseURL: "/api/" });

export default {
  missions: () => api.get("missions/"),
  mission: (id) => api.get(`missions/${id}/`),
  createMission: (data) => api.post("missions/", data),
  runMission: (id) => api.post(`missions/${id}/run/`),
  updateSubtask: (id, data) => api.patch(`subtasks/${id}/`, data),
  models: () => api.get("models/"),
  saveModel: (m) => (m.id ? api.patch(`models/${m.id}/`, m) : api.post("models/", m)),
};
```

### Routes (`web/src/router.js`)

```javascript
import { createRouter, createWebHistory } from "vue-router";
import Dashboard from "./views/Dashboard.vue";
import MissionView from "./views/MissionView.vue";
import Baskets from "./views/Baskets.vue";

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", component: Dashboard },
    { path: "/missions/:id", component: MissionView, props: true },
    { path: "/paniers", component: Baskets },
  ],
});
```

### Tableau de bord (`web/src/views/Dashboard.vue`)

```html
<template>
  <div class="container py-4">
    <h1 class="h3 mb-3">Nouvelle mission</h1>
    <textarea v-model="prompt" class="form-control mb-2" rows="4"></textarea>
    <div class="d-flex gap-2 mb-4">
      <input v-model.number="budget" type="number" step="0.5" class="form-control w-auto" />
      <button class="btn btn-primary" @click="create" :disabled="!prompt">Lancer le plan</button>
    </div>
    <h2 class="h5">Missions</h2>
    <div class="list-group">
      <router-link v-for="m in missions" :key="m.id" :to="`/missions/${m.id}`"
                   class="list-group-item d-flex justify-content-between">
        <span class="text-truncate">{{ m.prompt }}</span>
        <span class="badge bg-secondary">{{ m.status }}</span>
      </router-link>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from "vue";
import { useRouter } from "vue-router";
import api from "../api";

const prompt = ref(""), budget = ref(1), missions = ref([]);
const router = useRouter();
onMounted(async () => (missions.value = (await api.missions()).data));
async function create() {
  const { data } = await api.createMission({ prompt: prompt.value, budget_usd: budget.value });
  router.push(`/missions/${data.id}`);
}
</script>
```

### Vue mission (`web/src/views/MissionView.vue`)

Affiche le plan, permet de forcer un modèle par sous-tâche, puis de lancer. Rafraîchissement toutes les 3 s en attendant le WebSocket de la semaine 3.

```html
<template>
  <div class="container py-4" v-if="mission">
    <div class="d-flex justify-content-between align-items-center mb-3">
      <h1 class="h4 mb-0">{{ mission.prompt }}</h1>
      <button v-if="mission.status === 'planned'" class="btn btn-success" @click="run">Valider et exécuter</button>
    </div>
    <div class="row g-3">
      <div class="col-md-6 col-lg-4" v-for="st in mission.subtasks" :key="st.id">
        <div class="card h-100">
          <div class="card-header d-flex justify-content-between">
            <span>{{ st.kind }}</span>
            <span :class="['badge', badge(st.status)]">{{ st.status }}</span>
          </div>
          <div class="card-body">
            <p class="small">{{ st.instruction }}</p>
            <select class="form-select form-select-sm mb-2" v-model="st.model" @change="force(st)"
                    :disabled="mission.status !== 'planned'">
              <option :value="null">Auto (routeur)</option>
              <option v-for="m in models" :key="m.id" :value="m.id">{{ m.basket }} · {{ m.name }}</option>
            </select>
            <pre v-if="st.result" class="small bg-light p-2">{{ st.result }}</pre>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from "vue";
import api from "../api";

const props = defineProps(["id"]);
const mission = ref(null), models = ref([]);
let timer;
const load = async () => (mission.value = (await api.mission(props.id)).data);
onMounted(async () => {
  models.value = (await api.models()).data.filter((m) => m.active);
  await load();
  timer = setInterval(load, 3000);
});
onUnmounted(() => clearInterval(timer));
const force = (st) => api.updateSubtask(st.id, { model: st.model });
const run = async () => { await api.runMission(props.id); await load(); };
const badge = (s) => ({ done: "bg-success", failed: "bg-danger", to_review: "bg-warning", running: "bg-info" }[s] || "bg-secondary");
</script>
```

### Paniers (`web/src/views/Baskets.vue`)

Trois colonnes Bootstrap, une par panier (Claude, Cloud, Local) : liste des modèles, interrupteur actif/inactif, coûts en $ par million de jetons, bouton d'ajout. Même schéma que ci-dessus avec `api.models()` et `api.saveModel()`.

### Liaison avec Django

En développement, proxy Vite vers Django :

```javascript
// web/vite.config.js
export default { server: { proxy: { "/api": "http://localhost:8000" } } };
```

En production, `npm run build` puis servir `web/dist` par Nginx dans le Docker Compose.

## 12. Code de départ — semaine 3 (routage, coûts, temps réel)

### Files Celery selon le panier

Corrige le point laissé ouvert en semaine 1 : seules les tâches locales passent par la file `gpu`.

```python
# orchestrator/tasks.py — remplacer le décorateur de run_subtask par @shared_task
# et lancer les sous-tâches ainsi :
def dispatch(st):
    model = st.model or choose(st)
    queue = "gpu" if model and model.basket == "local" else "celery"
    run_subtask.apply_async(args=[st.id], queue=queue)
```

Dans `MissionViewSet.run`, remplacer `run_subtask.delay(st.id)` par `dispatch(st)`.

### Coûts et budget

```python
# orchestrator/costs.py
from decimal import Decimal
from django.db.models import Sum, F

def cost(model, tin, tout):
    return (Decimal(tin) * model.cost_in + Decimal(tout) * model.cost_out) / Decimal(1_000_000)

def mission_spent(mission):
    total = Decimal(0)
    for st in mission.subtasks.select_related("model"):
        if st.model:
            total += cost(st.model, st.tokens_in, st.tokens_out)
    return total + mission.claude_cost
```

Ajouter `claude_cost = DecimalField(default=0)` sur `Mission` pour cumuler le plan et les relectures. Dans `run_subtask`, avant tout appel non local :

```python
if model.basket != "local" and mission_spent(st.mission) >= st.mission.budget_usd:
    st.status = "budget_blocked"
    st.save()
    return
```

### Journal des appels

```python
# orchestrator/models.py
class CallLog(models.Model):
    subtask = models.ForeignKey(SubTask, null=True, on_delete=models.CASCADE)
    mission = models.ForeignKey(Mission, on_delete=models.CASCADE)
    role = models.CharField(max_length=20)   # plan, exec, review
    model_name = models.CharField(max_length=100)
    basket = models.CharField(max_length=10)
    prompt = models.TextField()
    response = models.TextField()
    tokens_in = models.IntegerField()
    tokens_out = models.IntegerField()
    duration_ms = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
```

Envelopper `call()` dans une fonction `logged_call(mission, subtask, role, ...)` qui chronomètre, appelle, puis crée la ligne `CallLog`. Les clés API ne passent jamais dans `prompt`.

### Temps réel avec Django Channels

Dépendances : `channels channels-redis daphne`.

```python
# orchestrator/consumers.py
from channels.generic.websocket import AsyncJsonWebsocketConsumer

class MissionConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.group = f"mission_{self.scope['url_route']['kwargs']['pk']}"
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        await self.channel_layer.group_discard(self.group, self.channel_name)

    async def subtask_update(self, event):
        await self.send_json(event["data"])
```

```python
# orchestrator/notify.py — appelé depuis les tâches Celery après chaque st.save()
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

def push(st):
    async_to_sync(get_channel_layer().group_send)(
        f"mission_{st.mission_id}",
        {"type": "subtask.update", "data": {"id": st.id, "status": st.status, "result": st.result}},
    )
```

Côté Vue, dans `MissionView.vue`, remplacer le `setInterval` par :

```javascript
const ws = new WebSocket(`ws://${location.host}/ws/missions/${props.id}/`);
ws.onmessage = (e) => {
  const u = JSON.parse(e.data);
  const st = mission.value.subtasks.find((s) => s.id === u.id);
  if (st) Object.assign(st, u);
};
onUnmounted(() => ws.close());
```

### Indicateurs du tableau de bord

Un endpoint `GET /api/stats/` renvoie, sur 24 h et sur 30 jours : dépense par panier, nombre d'appels, durée moyenne et taux de `redo` par modèle (calculés sur `CallLog`). Ces chiffres servent à ajuster `routing.yaml` : un modèle local souvent renvoyé en correction coûte plus en relecture Claude qu'il ne fait gagner.

## 13. Code de départ — semaine 4 (extensions)

### Bibliothèque d'agents

Un agent = un rôle, un prompt système, un modèle par défaut. Format compatible avec les fichiers `.claude/agents/*.md` de Claude Code (en-tête YAML + corps).

```python
# orchestrator/models.py
class Agent(models.Model):
    slug = models.SlugField(unique=True)          # ex. test-writer
    description = models.CharField(max_length=255)
    system_prompt = models.TextField()
    kinds = models.JSONField(default=list)        # types de sous-tâches couverts : ["tests"]
    default_model = models.ForeignKey(AIModel, null=True, on_delete=models.SET_NULL)
```

```python
# orchestrator/management/commands/import_agents.py
import pathlib, yaml
from django.core.management.base import BaseCommand
from orchestrator.models import Agent, AIModel

class Command(BaseCommand):
    def add_arguments(self, p):
        p.add_argument("folder", default=".claude/agents", nargs="?")

    def handle(self, folder, **_):
        for f in pathlib.Path(folder).glob("*.md"):
            _, head, body = f.read_text().split("---", 2)
            meta = yaml.safe_load(head)
            Agent.objects.update_or_create(slug=meta["name"], defaults={
                "description": meta.get("description", ""),
                "system_prompt": body.strip(),
                "kinds": meta.get("kinds", []),
                "default_model": AIModel.objects.filter(name=meta.get("model")).first(),
            })
```

Dans `run_subtask`, chercher l'agent dont `kinds` contient `st.kind` et passer son `system_prompt` à `call()` au lieu d'une chaîne vide. Le plan de Claude reçoit la liste des agents disponibles pour choisir des `kind` qui existent.

### ComfyUI (image, vidéo, musique)

ComfyUI expose une API HTTP : on lui envoie un workflow exporté au format API (JSON), puis on récupère les fichiers produits.

```python
# orchestrator/comfy.py
import json, time, requests, pathlib

COMFY = "http://comfyui:8188"

def run_workflow(workflow_file, prompt_text, out_dir):
    wf = json.loads(pathlib.Path(workflow_file).read_text())
    wf["6"]["inputs"]["text"] = prompt_text    # nœud du prompt : numéro à adapter au workflow
    pid = requests.post(f"{COMFY}/prompt", json={"prompt": wf}).json()["prompt_id"]
    while True:
        h = requests.get(f"{COMFY}/history/{pid}").json()
        if pid in h:
            break
        time.sleep(2)
    files = []
    for node in h[pid]["outputs"].values():
        for item in node.get("images", []) + node.get("gifs", []) + node.get("audio", []):
            data = requests.get(f"{COMFY}/view", params=item).content
            path = pathlib.Path(out_dir) / item["filename"]
            path.write_bytes(data)
            files.append(str(path))
    return files
```

Ajouter un quatrième type d'exécutant dans `AIModel` (`basket="local"`, `name="comfy:wan2.2-5b"` par exemple). Dans `connectors.call`, un nom commençant par `comfy:` appelle `run_workflow` et renvoie la liste des fichiers comme résultat. Toujours dans la file `gpu` : Ollama et ComfyUI ne doivent jamais charger la carte en même temps. Avant un job ComfyUI, décharger le modèle Ollama avec `keep_alive: 0`.

### Exécution en parallèle

Le plan de Claude indique les dépendances entre sous-tâches :

```json
[{"id": "a", "kind": "tests", "instruction": "...", "depends_on": []},
 {"id": "b", "kind": "review", "instruction": "...", "depends_on": ["a"]}]
```

Ajouter `ref = CharField` et `depends_on = JSONField(default=list)` sur `SubTask`. Lancement :

```python
def launch_ready(mission):
    done = set(mission.subtasks.filter(status="done").values_list("ref", flat=True))
    for st in mission.subtasks.filter(status="pending"):
        if set(st.depends_on) <= done:
            st.status = "queued"
            st.save()
            dispatch(st)
```

Appeler `launch_ready` au démarrage de la mission puis après chaque sous-tâche validée. Les tâches cloud partent en parallèle, les tâches locales s'alignent une à une dans la file `gpu`. Quand tout est `done`, Claude assemble le livrable final (dernier appel `role="assemble"`).

### Docker Compose (extrait)

```yaml
services:
  db: { image: postgres:16, env_file: .env }
  redis: { image: redis:7 }
  api: { build: ., command: daphne harness.asgi:application -b 0.0.0.0 -p 8000, env_file: .env, depends_on: [db, redis] }
  worker-cloud: { build: ., command: celery -A harness worker -Q celery --concurrency=4, env_file: .env }
  worker-gpu: { build: ., command: celery -A harness worker -Q gpu --concurrency=1, env_file: .env }
  ollama:
    image: ollama/ollama
    deploy: { resources: { reservations: { devices: [{ capabilities: [gpu] }] } } }
  comfyui:
    image: yanwk/comfyui-boot:cu124   # image communautaire, à vérifier
    deploy: { resources: { reservations: { devices: [{ capabilities: [gpu] }] } } }
  web: { image: nginx, volumes: ["./web/dist:/usr/share/nginx/html"], ports: ["8080:80"] }
```

Prérequis Debian 13 : pilote NVIDIA + `nvidia-container-toolkit` pour que Docker accède à la RTX 3060.
