# HANDOFF — Harness

_Dernière mise à jour : 2026-12-02, en cours de semaine 3 ; cahier des charges enrichi (semaine 5 ajoutée)._

## Où on en est

- Semaines 1 et 2 terminées et commitées (`f84bb46`, `5c22f66`).
- **Semaine 3 en cours** : le backend est terminé et testé (126 pytest). Côté interface, les vues Réglages et Journal
  sont écrites ; il reste les statistiques sur le tableau de bord et les actions de la vue mission (voir `docs/TODO.md`).
- Ce commit est un point d'étape de la semaine 3, pas sa fin : la vérification navigateur et le commit de fin de semaine restent à faire.
- **Cahier des charges enrichi** (section 3 : domaines métier, entrées / sorties de fichiers, découverte et installation
  des modèles locaux, outils classiques). Les ajouts sont rangés dans `docs/TODO.md`, lot « Semaine 5 », après la semaine 4.
  **Sept points (A1 à A7) modifient du code déjà livré ou posent un choix de conception : ils attendent l'arbitrage
  de l'utilisateur. Ne pas toucher au code qu'ils concernent avant sa réponse.**

## Prochaine étape précise

1. `frontend/src/views/Dashboard.vue` : ajouter une carte « Performance des modèles » qui lit `api.stats()`
   (bascule 24 h / 30 j ; colonnes : modèle, panier, appels, taux d'échec, durée moyenne, coût, relectures, taux de correction).
2. `frontend/src/views/MissionView.vue` + `components/SubTaskCard.vue` :
   - budget modifiable (`api.updateMission(id, { budget_usd })`) ;
   - bouton « Relancer » sur une sous-tâche `failed` / `budget_blocked` / `rejected` (`api.retrySubtask`) ;
   - bouton « Relancer les échecs » quand il y en a (`api.retryFailed`) ;
   - lien « Journal de la mission » vers `/journal?mission=<id>`.
3. Tests Vitest (`frontend/src/__tests__/`) pour Settings (enregistrement, doublon de type) et Journal (filtres → paramètres, export).
4. `cp .env.example .env` (WEB_PORT=8095 sur cette machine), `docker compose up -d --build`, vérifier dans le navigateur :
   Réglages → enregistrer → `backend/config/routing.yaml` réécrit ; Paniers → modifier → fichier réécrit ;
   Journal → filtres, détail, export ; mission → relance. Puis `docker compose down`, supprimer `.env`.
5. README (section semaine 3), TODO, HANDOFF, commit « Semaine 3 », résumé à l'utilisateur, attendre son « go ».

En parallèle : obtenir les réponses de l'utilisateur sur A1–A7 (`docs/TODO.md`, « À arbitrer avant la semaine 5 »).
La semaine 3 n'est pas concernée par ces arbitrages ; la semaine 4 l'est en partie (la bibliothèque d'agents devra se
rattacher aux domaines, et l'exécution parallèle devra relier les fichiers d'entrée / sortie si A4 est accepté).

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
- **Pas de sous-agents** jusqu'ici : les tâches restaient séquentielles et le coût de relance de contexte dépassait le gain.

## Pièges rencontrés (à ne pas réintroduire)

- redis-py 8 a un `socket_timeout` de 5 s, égal à l'attente bloquante de channels_redis → WebSocket coupés toutes les 5 s.
  Corrigé par `socket_timeout: 30` dans `harness/settings/base.py::channel_layers` (test de non-régression).
- Sans clé, le SDK anthropic lève `TypeError` (pas une `AnthropicError`) → converti en `ConnectorError` dans `connectors/claude.py`.
- `acks_late` : une tâche redistribuée après l'arrêt d'un worker doit pouvoir reprendre une sous-tâche restée `running`
  (`delivery_info["redelivered"]` dans `tasks.run_subtask`).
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
