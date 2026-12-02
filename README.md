# Harness — orchestrateur multi-agents

Claude planifie, route et relit ; des modèles locaux (Ollama, ComfyUI) et cloud (OpenRouter) exécutent.
Référence : `docs/Cahier des charges — Orchestrateur multi-agents Claude.md`.

```
backend/    Django + DRF + Celery (projet `harness`, app `orchestrator`)
frontend/   Vue 3 + Vite + Bootstrap, servi par Nginx (semaine 2)
```

## Prérequis côté hôte (Debian 13)

- Docker + Docker Compose, pilote NVIDIA + `nvidia-container-toolkit` (pour ComfyUI en semaine 4).
- **Ollama tourne sur l'hôte, pas dans Docker.** Il doit écouter sur toutes les interfaces pour que
  les conteneurs le joignent via `host.docker.internal` : régler `OLLAMA_HOST=0.0.0.0`.

  ```bash
  sudo systemctl edit ollama
  # ajouter :
  # [Service]
  # Environment="OLLAMA_HOST=0.0.0.0"
  sudo systemctl daemon-reload && sudo systemctl restart ollama
  ss -ltn | grep 11434        # doit afficher *:11434 ou 0.0.0.0:11434
  ```

  Ollama n'a pas d'authentification : bloquez le port 11434 depuis l'extérieur au pare-feu
  (n'autorisez que le réseau local / les réseaux Docker).
- Modèles locaux utilisés par défaut : `ollama pull qwen3.5:9b` et `ollama pull qwen2.5-coder:14b`.

## Lancer avec Docker

```bash
cp .env.example .env      # puis renseigner ANTHROPIC_API_KEY, OPENROUTER_API_KEY, mots de passe
docker compose up -d --build
```

Services : `db` (PostgreSQL), `redis`, `api` (Daphne, port 8000 interne), `worker-cloud` (file `celery`,
concurrence 4 : Claude, OpenRouter), `worker-gpu` (file `gpu`, concurrence 1 : Ollama), `web` (Nginx, port 8080,
proxy `/api` et `/ws` vers `api`). Au démarrage, `api` applique les migrations et crée les modèles de départ.

Ligne de commande dans le conteneur :

```bash
docker compose exec api python manage.py run_mission "Écris une fonction slugify en Python et ses tests"
```

## Développement sans Docker

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
export OLLAMA_URL=http://localhost:11434/v1     # .env pointe vers host.docker.internal
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_models
.venv/bin/python manage.py run_mission "…"       # exécution séquentielle, sans Celery ni Redis
.venv/bin/pytest                                  # tests (appels Claude / Ollama / OpenRouter simulés)
```

SQLite est utilisé par défaut hors Docker ; `DATABASE_URL` bascule vers PostgreSQL.

## Routage

`backend/routing.yaml` (monté dans les conteneurs, relu à chaud) : type de sous-tâche → panier de départ,
panier par défaut, ordre de repli `local → cloud → claude`. Une sous-tâche `sensitive` ne passe jamais par
le panier cloud (OpenRouter). Claude relit chaque résultat : au plus deux corrections, puis il reprend la tâche.

## API (semaine 1)

| Méthode | URL | Rôle |
| --- | --- | --- |
| GET/POST | `/api/missions/` | lister / créer une mission (le plan est demandé à Claude) |
| GET | `/api/missions/{id}/` | mission, sous-tâches, dépense |
| POST | `/api/missions/{id}/run/` | valider le plan et lancer |
| POST | `/api/missions/{id}/replan/` | redemander un plan |
| PATCH | `/api/subtasks/{id}/` | forcer un modèle, modifier consigne / type / sensibilité (avant lancement) |
| GET/POST/PATCH/DELETE | `/api/models/` | gérer les paniers de modèles |
