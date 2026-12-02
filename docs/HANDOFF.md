# HANDOFF — Harness

_Dernière mise à jour : 2026-12-02, semaine 4 terminée (ComfyUI sur l'hôte : image, vidéo, musique)._

## Où on en est

- Semaines 1 à 4 commitées. Tests : 177 pytest, 24 Vitest.
- ComfyUI v0.47.1 installé **sur l'hôte** (choix de l'utilisateur) : `~/ComfyUI`, service `systemctl --user` `comfyui`,
  écoute 127.0.0.1 et 172.17.0.1 (pont Docker). Z-Image-Turbo int8 téléchargé (11,3 Go, tailles vérifiées).
  Vérifié : image générée en ~35 s via le connecteur, puis mission image + texte sous Docker (file `gpu`),
  Ollama déchargé avant ComfyUI et ComfyUI libéré (190 Mo restants) avant Ollama.
- Vidéo (Wan 2.2 TI2V 5B, ~16 min par clip de 5 s) et musique (ACE-Step 1.5, ~6 s pour 30 s) installées et testées
  réellement après que l'utilisateur a libéré de l'espace (26 Go libres sur /home ensuite). Limite : pilote NVIDIA 550
  trop ancien pour les noyaux CUDA de `comfy_kitchen` → codes audio d'ACE-Step désactivés (voir TODO, problèmes connus).
- **A1–A8 tranchés en relisant le cahier des charges** à la demande de l'utilisateur (« relis le cahier de charge et continue ») :
  détail dans `docs/TODO.md`. Semaine 5 en cours, priorité 1 : domaine Documents de bout en bout.

## Prochaine étape précise

1. Obtenir les réponses A1–A8 (en particulier A1, A2, A3, A4, A6 pour le domaine Documents).
2. Semaine 5, P1 — domaine Documents de bout en bout : dépôt de PDF (interface, API, `run_mission --input`),
   outils PyMuPDF / OCRmyPDF, modèle local de compréhension (glm-ocr ou minicpm-v4.5, déjà installés), relecture
   par Claude, livrable dans `output/`.
3. Suggérer à l'utilisateur la mise à jour du pilote NVIDIA (≥ 570) pour réactiver `generate_audio_codes` dans
   `ace-step-music.json` (meilleure musique) ; c'est une action `sudo` sur l'hôte, à lui de la faire.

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
- **Agents en base, exemples dans `backend/config/agents/`** et non `.claude/agents/` à la racine (Claude Code les
  chargerait comme ses propres sous-agents). Import au démarrage avec `--if-empty` pour ne jamais écraser l'interface.
  Rattachement aux domaines en attente de A1.
- **Types média réservés à ComfyUI** (`MEDIA_KINDS`) et modèles `comfy:` exclus des tâches texte : évite qu'une tâche image
  retombe sur un modèle de texte (ou l'inverse) lors du repli.
- **Bascule GPU par processus** (`connectors/gpu.py`) : toutes les tâches GPU passent par l'unique processus du worker `gpu`,
  qui mémorise le dernier occupant de la carte.
- **Assemblage** : une seule sous-tâche → pas d'appel à Claude ; sans Claude → résultats mis bout à bout (livrable toujours disponible).
- **Workflows ComfyUI génériques** : marqueurs `{{prompt}}` / `{{seed}}` plutôt que des numéros de nœuds codés en dur
  (le cahier utilisait `wf["6"]`, propre à un workflow donné).
- **ComfyUI sur l'hôte plutôt qu'en conteneur** (choix de l'utilisateur ; `nvidia-container-toolkit` absent), comme Ollama.
  Écoute limitée à 127.0.0.1 et 172.17.0.1 car ComfyUI n'a pas d'authentification. Le service redémarre seul si
  docker0 n'existe pas encore au démarrage (`Restart=on-failure`).
- **Z-Image-Turbo en int8** (template officiel `image_z_image_turbo_int8`) plutôt que bf16 : 11,3 Go au lieu de 19 Go,
  diffusion 5,8 Go + encodeur 5,3 Go chargés l'un après l'autre sur 12 Go ; nvfp4 exclu (cartes Blackwell uniquement).
- **Pour ComfyUI, seule la consigne est transmise** (pas le prompt système de l'agent) : c'est la *description* des agents
  média, lue par le planificateur, qui demande des consignes en anglais.
- **Workflows vidéo et musique repris des templates officiels** (`video_wan2_2_5B_ti2v`, `audio_ace_step_1_5_split`),
  convertis au format API ; musique ramenée de 120 s à 30 s pour la vitesse.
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
