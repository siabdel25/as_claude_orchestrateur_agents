# HANDOFF — Harness

_Dernière mise à jour : 2026-12-02, fin de semaine 3._

## Où on en est

- Semaines 1, 2 et 3 terminées et commitées (dernier commit : « Semaine 3 »). Tests : 135 pytest, 20 Vitest.
- Semaine 3 vérifiée dans le navigateur sous Docker (port 8095 sur cette machine) : budget bloquant puis relevé,
  relance (reprise à la relecture), journal et export, réglages et paniers réécrivant `backend/config/routing.yaml`.
- Contexte Ollama réglé par modèle après mesure sur la RTX 3060 (demande de l'utilisateur) : voir README.
- **Cahier enrichi deux fois (semaine 5)** : domaines, fichiers, découverte de modèles, outils ; puis paniers
  recommandés par domaine, priorités après la semaine 4 (P1 Documents → P2 authentification et missions de référence
  → P3 autres domaines → plus tard découverte Hugging Face), authentification, missions de référence.
  Huit points A1–A8 attendent l'arbitrage de l'utilisateur (`docs/TODO.md`). Ne pas toucher au code qu'ils concernent avant sa réponse.

## Prochaine étape précise

Attendre le « go » de l'utilisateur pour la semaine 4 (et ses réponses sur A1–A7, qui influencent la semaine 4) :

1. **Bibliothèque d'agents** : modèle `Agent` (slug, description, prompt système, `kinds`, modèle par défaut),
   commande `import_agents` (format `.claude/agents/*.md`), vue Agents ; `execute_subtask` utilise le prompt système
   de l'agent dont `kinds` contient `st.kind` ; le planificateur reçoit la liste des agents.
   Si A1 est tranché « domaines en base », prévoir dès maintenant le rattachement agent ↔ domaine.
2. **Exécution parallèle** : `ref` et `depends_on` existent déjà sur `SubTask` ; ajouter `launch_ready(mission)`
   (au lancement et après chaque sous-tâche validée), ne dispatcher que les sous-tâches dont les dépendances sont `done`,
   transmettre les résultats des dépendances dans le prompt ; assemblage final par Claude (`CallRole.ASSEMBLE`).
3. **ComfyUI** (modèles recommandés : Z-Image-Turbo 6B ou FLUX.2 [klein] 4B pour l'image, Wan 2.2 TI2V 5B pour la vidéo) : service Docker (image à vérifier), `connectors/comfy.py` (`comfy:` → workflow JSON, fichiers dans
   `artifacts/`), file `gpu`, décharger Ollama (`keep_alive: 0`) avant chaque job ComfyUI ; VRAM ComfyUI au tableau de bord.
4. Tests, vérification navigateur, README, TODO, HANDOFF, commit « Semaine 4 ».

## Décisions et raisons

- **Django + DRF** et non FastAPI (le cahier mentionnait FastAPI en semaine 1, mais la stack imposée est Django) — validé par l'utilisateur.
- **Ollama sur l'hôte**, joint par `host.docker.internal` (`extra_hosts` sur api, worker-cloud, worker-gpu) — consigne de l'utilisateur.
- **API Messages d'Anthropic** derrière `connectors/claude.py` (et non le Claude Agent SDK) : pas de CLI Node dans les conteneurs ; remplaçable plus tard.
  Sorties JSON structurées (`output_config.format`) pour le plan et la relecture ; repli serveur `fallbacks: "default"` (désactivable par `CLAUDE_FALLBACKS=`).
- **« sensitive » interdit seulement OpenRouter** ; Claude reste autorisé (planification, relecture, reprise) — choix (a) validé par l'utilisateur.
- **`routing.yaml` est la source de vérité** (règles, repli, budget par défaut ET paniers de modèles), comme le demande le cahier
  (« éditable dans l'interface et dans le fichier YAML »). La base `AIModel` en est le miroir : fichier modifié → synchro de la base ;
  modification dans l'interface → base puis réécriture atomique du fichier. Le fichier est dans `backend/config/` parce qu'un
  fichier monté seul dans Docker ne peut pas être remplacé atomiquement (renommage impossible sur un bind mount de fichier).
- **Le journal `CallLog` fait foi pour les dépenses** (`costs.mission_spent`). `Mission.claude_cost` (plan + relectures) et
  `SubTask.cost_usd` restent des compteurs d'affichage.
- **Budget** vérifié avant chaque appel payant (cloud, Claude) ; le local continue de tourner. Bloqué → `budget_blocked`,
  relance possible après hausse du budget (reprise à la relecture si un résultat existe).
- **Montants renvoyés par l'API** formatés à 6 décimales (`costs.money`) pour être identiques sous SQLite et PostgreSQL.
- **Clés API** : jamais affichées ; `/api/routing/` n'indique que leur présence. `calllog.redact` masque toute valeur de clé dans le journal.
- **Ollama via son API native** (`connectors/ollama.py`, `/api/chat`) et non l'endpoint OpenAI-compatible : seul moyen
  de régler `num_ctx` par appel et `think: false`. Sans cela, `qwen3.5:9b` réfléchissait jusqu'à remplir les 4096 jetons
  de contexte par défaut et renvoyait une réponse vide (94 s) ; après : 7 jetons, < 1 s une fois chargé.
- **Contexte par modèle** (`num_ctx` dans routing.yaml ↔ `AIModel.context_length`), mesuré : qwen3.5:9b 64k (6,4 Go),
  qwen2.5-coder:14b 16k (9,7 Go ; déborde sur CPU dès 24k), défaut `OLLAMA_NUM_CTX=16384`. Une valeur globale 32k/64k
  aurait fait déborder le 14b sur le CPU.
- **Pas de sous-agents** jusqu'ici : les tâches restaient séquentielles et le coût de relance de contexte dépassait le gain.

## Pièges rencontrés (à ne pas réintroduire)

- redis-py 8 a un `socket_timeout` de 5 s, égal à l'attente bloquante de channels_redis → WebSocket coupés toutes les 5 s.
  Corrigé par `socket_timeout: 30` dans `harness/settings/base.py::channel_layers` (test de non-régression).
- Sans clé, le SDK anthropic lève `TypeError` (pas une `AnthropicError`) → converti en `ConnectorError` dans `connectors/claude.py`.
- `acks_late` : une tâche redistribuée après l'arrêt d'un worker doit pouvoir reprendre une sous-tâche restée `running`
  (`delivery_info["redelivered"]` dans `tasks.run_subtask`).
- `routing_config.export_models()` (modification depuis l'interface) doit lire le fichier **sans** resynchroniser la base
  (`read(sync=False)`) : sinon, dans un processus fraîchement démarré, l'ancien fichier écrasait la modification qui venait
  d'être enregistrée (bug trouvé en navigateur, test `test_ui_edit_survives_fresh_process`).
- Champs `<input type="number">` : `step` doit être compatible avec `min` (min 0.01 + step 0.5 rendait 1 $ et 2 $ invalides ;
  coûts à 4 décimales → step 0.0001 ; contexte → min 512 step 512). Test Vitest « champs de budget ».
- Les tests ont chacun leur copie de `routing.yaml` (fixture autouse `routing_file` dans `tests/conftest.py`) : ne jamais faire
  écrire un test dans `backend/config/routing.yaml`.

## Impact du cahier enrichi sur l'existant (résumé de A1–A7)

| Point | Code déjà livré concerné |
| --- | --- |
| A1 domaines prioritaires sur `routing.yaml` | `routing_config.py`, `router.py`, `prompts.planner_system` |
| A2 « local uniquement » vs décision (a) | `router.is_allowed`, relecture / reprise dans `services.py` |
| A3 outil = 4ᵉ exécutant avant le local | `models.Basket`, `routing.yaml` (fallback), `tasks.queue_for`, page Paniers, stats |
| A4 fichiers dans le plan, résultats JSON | `planning.PLAN_SCHEMA`, `prompts.EXECUTOR`, `services.execute_subtask` |
| A5 installation de paquets | `backend/Dockerfile`, requirements |
| A6 client / domaine sur `Mission` | `models.Mission`, `MissionSerializer`, `Dashboard.vue`, `run_mission` |
| A7 recherche Ollama | aucun (nouveau), mais conditionne la conception de la découverte |
| A8 authentification | toutes les vues de `api.py`, `consumers.py` (WebSocket), `run_mission`, `frontend` (connexion, CSRF), tous les tests |

## Problèmes ouverts

Voir la section « Problèmes connus » de `docs/TODO.md` (port 8080 occupé ici par un autre projet, API sans authentification,
aucun appel réel Claude/OpenRouter testé faute de clés, dépendances non respectées par `run` avant la semaine 4, etc.).

## Commandes utiles

```bash
cd backend && .venv/bin/pytest && .venv/bin/ruff check .        # tests + lint backend
cd frontend && npx vitest run && npm run build                     # tests + build frontend
cd backend && .venv/bin/python manage.py run_mission "…" --yes     # mission en ligne de commande (OLLAMA_URL=http://localhost:11434/v1)
docker compose up -d --build                                       # pile complète (WEB_PORT dans .env)
```
