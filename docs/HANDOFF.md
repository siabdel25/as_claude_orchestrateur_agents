# HANDOFF — Harness

_Dernière mise à jour : 2026-12-03, semaine 5 — P1 (Documents, y compris modèles de mission) et P2 (authentification, missions de référence) faites._

## Où on en est

- Semaines 1 à 4 terminées ; ComfyUI sur l'hôte avec image (Z-Image-Turbo), vidéo (Wan 2.2) et musique (ACE-Step 1.5).
- A1–A8 tranchés en relisant le cahier des charges (détail dans `docs/TODO.md`).
- **Semaine 5, P1 — domaine Documents de bout en bout** : clients, domaines (règles, agents, modèles préférés,
  confidentialité), outils sans IA (`pdf_text`, `pdf_ocr`), fichiers de mission (entrées, conversion texte / images,
  sorties JSON, relecture du contenu, publication dans output/, zip), interface (création avec fichiers, page Domaines,
  fichiers par zone), CLI `--input`. Testé réellement sous Docker : 2 factures (native, scannée) → outils + glm-ocr +
  qwen3.5:9b → JSON exact. Tests : 203 pytest, 27 Vitest.
- Défaut trouvé à l'essai réel et corrigé : le modèle préféré de l'agent passait avant les outils.
- **P2 — Authentification faite** : session + CSRF (interface), jeton (API), missions privées, configuration réservée
  aux admins, WebSocket protégé, `ensure_admin` au démarrage, page de connexion, /admin stylée (WhiteNoise).
  Vérifié sous Docker avec un admin et une utilisatrice ; comptes de test supprimés ensuite (l'admin sera créé depuis
  le `.env` de l'utilisateur).
- **P2 — Missions de référence faites** : `run_benchmark`, cas documents/factures (5 factures, 35 champs), historique.
  Mesuré réellement : qwen3.5:9b 100 % en 11 s, qwen2.5-coder:14b 100 % en 48 s (2 exécutions gardées en base comme
  référence). Défauts trouvés et corrigés : un modèle recopiait ses entrées comme fichiers de sortie (noms de fichiers
  désormais imposés par le schéma JSON) ; fichiers rangés par client de la mission. Tests : 231 pytest, 31 Vitest.

- **P1 terminée (2026-12-03)** : dernier point = modèles de mission par domaine (`Domain.templates`, migration 0010,
  clé `templates` des YAML, validation `clean_templates`, sélecteur sur la création de mission, liste sur la page
  Domaines). 4 modèles pour Documents. Tests : 232 pytest, 32 Vitest. Les modèles ne s'éditent que dans le YAML
  (l'interface les affiche, la sauvegarde d'un domaine ne les touche pas).
- **Pilote NVIDIA** : toujours en 550 (Debian n'offre que du 550). Script de mise à jour prêt dans le scratchpad
  (dépôt NVIDIA, `nvidia-open`), à lancer par l'utilisateur avec sudo puis redémarrage ; ensuite remettre
  `generate_audio_codes: true` dans `ace-step-music.json` et retester la musique.

- **Essai réel avec Claude (2026-12-03)** — clé dans `.env`, base SQLite jetable, Ollama local. Trois défauts trouvés et
  corrigés : (1) glm-ocr recevant 2 scans n'en lisait qu'un → un appel par document pour un modèle de vision local
  (`services._file_groups`) ; benchmark 80 % → 100 % ; (2) le plan de Claude contenait `input/*.pdf` (jamais résolu,
  donc aucun fichier lu) et `<nom_pdf>.txt` (nom littéral) → jokers acceptés dans `inputs`, noms à trous écartés des
  `outputs`, consigne du planificateur précisée (plan revérifié : noms réels). Tests : 234 pytest. Coûts : benchmark ≈ 0,06 $,
  plan ≈ 0,055 $.
- **Rapport complet des essais** : `docs/rapport-tests-domaines.md` (cas d'usage par domaine, paniers, outils, appels, coûts, défauts). Version illustrée : artefact https://claude.ai/artifact/SmQB3tNkuoTT13U9nqrCd9.
- **Problème ouvert majeur** : Ollama utilise le CPU seul (voir TODO, « Problèmes connus ») ; probablement le pilote 550.

- **Version démo** : `./demo/run-demo.sh up` (port 8095, données fictives dans `demo/data`, mission préchargée, scénario
  `docs/demo-scenario.md`). Vérifié sans clé : démarrage, connexion, isolation des comptes, OCR des scans. **Pas encore
  répété de bout en bout** avec Claude et des modèles locaux. `backend/Dockerfile` : `/app/config` appartient désormais à `app`
  (volume nommé de la démo). Tests : 239 pytest.

## Prochaine étape précise

1. Mettre à jour le pilote NVIDIA (script prêt, sudo), vérifier `ollama ps` (doit afficher du GPU), puis lancer une
   mission complète depuis l'interface (plan de Claude → exécution → output/) et `run_benchmark documents` (~11 s attendues).
2. P3 : domaines Visuels produits (ComfyUI, rembg, Pillow, validation visuelle par Claude) et Code.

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
- **Outils = panier `tool`** (modèles `tool:<nom>` synchronisés depuis routing.yaml, code dans `tools.py`) : ils
  réutilisent toute la mécanique (routeur, journal, coûts à 0, stats). Ordre : modèle forcé → outils → modèle de
  l'agent → chaîne. Pas de relecture Claude pour un outil (mécanique). File `celery` (CPU).
- **Domaine sans cloud = toutes ses sous-tâches confidentielles** ; Claude reste autorisé (A2, P1 du cahier).
- **pdfplumber + pypdfium2** plutôt que PyMuPDF (AGPL) ; OCRmyPDF (MPL-2.0) + Tesseract dans l'image Docker
  (absents de l'hôte : en dev, `pdf_ocr` échoue proprement et le routeur passe au modèle de vision).
- **Sorties JSON** : format imposé via `format` (Ollama) et structured outputs (Claude) ; OpenRouter sans contrainte ;
  repli texte (le texte entier devient le fichier attendu s'il n'y en a qu'un).
- **Authentification** : `SessionAuthentication` + `TokenAuthentication` DRF, `IsAuthenticated` par défaut ;
  `IsAdminOrReadOnly` pour la configuration (lecture nécessaire aux listes de l'interface) ; filtrage par `owner`
  dans chaque vue (un admin voit tout). Connexion protégée par `csrf_protect` même sans session. Les tests utilisent
  la fixture `api` (admin authentifié) de `conftest.py` ; les tests WebSocket passent un vrai cookie de session.
- **Missions de référence avec plan fixe et `--no-review`** : mesurer les modèles et outils sans la variabilité du
  planificateur ni le coût / la disponibilité de Claude ; `--planner` et la relecture restent disponibles.
- **Sorties de fichiers** : le schéma JSON impose les noms attendus (`enum`), décodage contraint par Ollama ; tout
  autre nom est écarté.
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
