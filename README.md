# Harness — orchestrateur multi-agents

Claude planifie, route et relit ; des modèles locaux (Ollama, ComfyUI) et cloud (OpenRouter) exécutent.
Référence : `docs/Cahier des charges — Orchestrateur multi-agents Claude.md`.

```
backend/    Django + DRF + Celery (projet `harness`, app `orchestrator`)
frontend/   Vue 3 + Vite + Bootstrap, servi par Nginx (proxy /api, /admin, /ws)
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

## Authentification

Connexion obligatoire pour l'interface et l'API (cahier, priorité 2) :

- **Premier administrateur** : `HARNESS_ADMIN_USER` / `HARNESS_ADMIN_PASSWORD` (12 caractères minimum) dans `.env`,
  créé au premier démarrage (`manage.py ensure_admin`) ; les missions sans propriétaire lui sont attribuées.
  Autres comptes : interface d'administration Django (`/admin`) ou `manage.py createsuperuser`.
- **Interface** : page de connexion, session (cookie HttpOnly, 12 h) protégée par CSRF ; essais limités (`LOGIN_THROTTLE`, 10/min).
- **API et scripts** : jeton par utilisateur (`POST /api/auth/token/` une fois connecté ; `DELETE` le révoque),
  en-tête `Authorization: Token <jeton>`. Sur le serveur, `run_mission --user <identifiant>` (défaut : premier administrateur).
- **Droits** : chacun ne voit que ses missions (sous-tâches, journal, fichiers, flux WebSocket compris) ;
  les administrateurs voient tout et sont seuls à modifier paniers, domaines, agents et réglages
  (lecture autorisée à tous pour les listes de l'interface) ; tout utilisateur peut créer un client.
- **Réseau** : interface prévue pour le réseau local uniquement ; accès distant éventuel par VPN, jamais exposée
  directement sur Internet (pas de HTTPS dans cette pile).

## Lancer avec Docker

```bash
cp .env.example .env      # puis renseigner ANTHROPIC_API_KEY, OPENROUTER_API_KEY, HARNESS_ADMIN_PASSWORD, mots de passe
docker compose up -d --build
```

Interface : http://localhost:8080 (port réglable par `WEB_PORT` dans `.env` si 8080 est déjà pris).

Services : `db` (PostgreSQL), `redis`, `api` (Daphne : HTTP + WebSocket, port 8000 interne), `worker-cloud`
(file `celery`, concurrence 4 : Claude, OpenRouter), `worker-gpu` (file `gpu`, concurrence 1 : Ollama),
`web` (Nginx : sert l'app Vue, proxy `/api`, `/admin` et `/ws` vers `api`).
Au démarrage, `api` applique les migrations et crée les modèles de départ.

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
Sans `CHANNEL_REDIS_URL`, le temps réel utilise une couche en mémoire (un seul processus).

Interface en développement (proxy Vite vers Django sur le port 8000) :

```bash
cd backend && .venv/bin/python manage.py runserver      # ASGI via daphne : HTTP + WebSocket
cd frontend && npm install && npm run dev               # http://localhost:5173
cd frontend && npm test                                 # tests Vitest
```

## Routage, paniers et budget

`backend/config/routing.yaml` est la source de vérité (dossier monté dans les conteneurs, relu à chaud) :

- `rules` : type de sous-tâche → panier de départ ; `default` ; `fallback` : ordre de repli `local → cloud → claude` ;
- `budget.default_mission_usd` : budget plafond proposé pour une nouvelle mission ;
- `baskets` : modèles de chaque panier (coûts $/M jetons, priorité, `num_ctx` pour les modèles locaux, actif).

Le fichier se modifie à la main ou depuis l'interface (Réglages, Paniers), qui le réécrit de façon atomique ; un
fichier modifié à la main resynchronise la base. Une sous-tâche `sensitive` ne passe jamais par le panier cloud.
Claude relit chaque résultat : au plus deux corrections, puis il reprend la tâche.

Budget : vérifié avant chaque appel payant (cloud, Claude) ; le local continue de tourner. Une sous-tâche bloquée
(`budget_blocked`) se relance depuis la vue mission après avoir augmenté le budget.

## Modèles locaux (Ollama)

Le panier local passe par l'API native d'Ollama (`/api/chat`) pour régler le contexte par modèle et couper la
réflexion des modèles qui « pensent » (`OLLAMA_THINK=false`), sinon elle peut remplir tout le contexte avant la réponse.

Contexte mesuré sur la RTX 3060 (12 Go) — au-delà, Ollama déborde sur le CPU et devient beaucoup plus lent :

| Modèle | Contexte retenu | VRAM |
| --- | --- | --- |
| `qwen3.5:9b` | 65 536 | 6,4 Go |
| `qwen2.5-coder:14b` | 16 384 | 9,7 Go (24k : 1,1 Go sur CPU ; 32k max : 2,1 Go sur CPU) |
| autre modèle | `OLLAMA_NUM_CTX` (16 384) | — |

Pour mesurer un nouveau modèle : `curl localhost:11434/api/generate -d '{"model":"…","prompt":"ok","stream":false,"options":{"num_ctx":32768}}'`
puis `curl localhost:11434/api/ps` (comparer `size` et `size_vram`).

## Agents

Un agent = un rôle, un prompt système, les types de sous-tâches qu'il couvre (`kinds`) et un modèle préféré.
Au plan, chaque sous-tâche reçoit le premier agent actif qui couvre son type (modifiable avant validation) ;
à l'exécution, son prompt système remplace le prompt générique et son modèle préféré passe en premier
(après un modèle forcé à la main ; jamais un modèle cloud pour une sous-tâche sensible). Le planificateur reçoit la liste des agents.

- Vue **Agents** : création, modification, activation.
- `manage.py import_agents [dossier]` (défaut `backend/config/agents/`, 7 exemples) et `manage.py export_agents <dossier>` :
  format `.claude/agents/*.md` de Claude Code (en-tête YAML `name`, `description`, `model`, plus `kinds` ; corps = prompt système).
  Au premier démarrage Docker, les exemples sont importés (`--if-empty` : jamais réimportés ensuite).
- Les exemples ne sont pas placés dans `.claude/agents/` à la racine : Claude Code les chargerait comme ses propres sous-agents.

## Exécution parallèle et livrable final

Les sous-tâches dont les dépendances (`depends_on`) sont validées partent dès que possible : les tâches cloud et Claude
en parallèle, les tâches locales une à une dans la file `gpu`. Les résultats des dépendances sont transmis dans la
consigne de la sous-tâche suivante. Une dépendance en échec met la mission en pause (statut échec, message explicite) ;
la relancer reprend la mission. Quand tout est validé, Claude assemble le livrable final (une seule sous-tâche : son
résultat est le livrable). Sans Claude (budget atteint, clé absente), le livrable est la suite des résultats.

## ComfyUI (image, vidéo, musique)

- Un modèle `comfy:<nom>` du panier local exécute `backend/config/workflows/<nom>.json` (voir le README de ce dossier).
- Les types `image`, `video`, `audio`, `music` ne vont qu'à ces workflows ; les fichiers produits arrivent dans
  `artifacts/<client>/<mission>/work/` et s'affichent dans la vue mission (aperçu, téléchargement).
- Une seule charge sur la carte : avant un job ComfyUI, les modèles Ollama sont déchargés (`keep_alive: 0`) ;
  avant un appel Ollama, ComfyUI libère sa VRAM (`/free`).
- **Installation retenue : ComfyUI sur l'hôte**, comme Ollama (`COMFY_URL=http://host.docker.internal:8188`) :

  ```bash
  git clone --depth 1 --branch v0.47.1 https://github.com/comfyanonymous/ComfyUI ~/ComfyUI
  cd ~/ComfyUI && python3 -m venv .venv
  .venv/bin/pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu126  # pilote 550 OK
  .venv/bin/pip install -r requirements.txt
  # service utilisateur : ~/.config/systemd/user/comfyui.service, écoute 127.0.0.1 (navigateur) et 172.17.0.1 (pont
  # Docker = host.docker.internal) — jamais le réseau local : ComfyUI n'a pas d'authentification
  systemctl --user enable --now comfyui
  ```

  Modèle installé : **Z-Image-Turbo** (Apache 2.0), variante int8 du template officiel ComfyUI — 11,3 Go dans
  `~/ComfyUI/models/` : `diffusion_models/z_image_turbo_int8_convrot.safetensors`,
  `text_encoders/qwen_3_4b_fp8_mixed.safetensors`, `vae/ae.safetensors` (dépôt `Comfy-Org/Z-Image-Turbo`).
  Workflow `backend/config/workflows/z-image-turbo.json` (8 étapes, 1024×1024), modèle `comfy:z-image-turbo`,
  agent `image-maker` (type `image`). Mesuré sur la RTX 3060 : **~35 s par image**, chargement compris.
- Vidéo et musique installées (templates officiels ComfyUI, mesurés sur la RTX 3060) :

  | Modèle harness | Workflow | Sortie | Temps | Fichiers (dans `~/ComfyUI/models/`) |
  | --- | --- | --- | --- | --- |
  | `comfy:z-image-turbo` | `z-image-turbo.json` | image PNG 1024×1024 | ~35 s | 11,3 Go |
  | `comfy:wan22-video` | `wan22-video.json` | vidéo MP4 1280×704, 5 s, 24 im/s | **~16 min** | 16,9 Go (Wan 2.2 TI2V 5B fp16, umt5 fp8, VAE) |
  | `comfy:ace-step-music` | `ace-step-music.json` | MP3 instrumental 30 s | ~6 s | 9,3 Go (ACE-Step 1.5 turbo, 2 encodeurs Qwen, VAE) |

  Agents `image-maker`, `video-maker`, `music-maker` (types `image`, `video`, `music` / `audio`). Pour ComfyUI, seule la
  consigne est transmise : la description de l'agent demande au planificateur de la rédiger en anglais (Wan 2.2 suit mal le français).
  **Pilote NVIDIA 550** : les noyaux CUDA de `comfy_kitchen` exigent un pilote plus récent pour la génération des
  « codes audio » d'ACE-Step ; le workflow musique les désactive (`generate_audio_codes: false`), au prix d'un rendu moins
  structuré. Mettre à jour le pilote (570 ou plus) pour les réactiver.
- Variante conteneur : `docker compose --profile comfy up -d` (image `yanwk/comfyui-boot:cu126-slim`),
  `COMFY_URL=http://comfyui:8188` ; prérequis : `nvidia-container-toolkit` (absent sur cette machine).

## Domaines métier et fichiers (semaine 5, priorité 1 : Documents)

- **Domaines** (page Domaines, `/api/domains/`, `manage.py import_domains`, exemples dans `backend/config/domains/`) :
  agents du domaine (le planificateur n'utilise qu'eux), modèles et outils préférés dans l'ordre (ils remplacent le
  choix global dans chaque panier), règles « type → panier » prioritaires sur `routing.yaml`, et « données locales
  uniquement » (jamais OpenRouter ; Claude relit). Domaine fourni : **documents** (PDF, OCR).
- **Clients** : chaque mission a un client (« default » si absent) et un domaine (« Général » si absent), non modifiables ensuite.
- **Fichiers** : `artifacts/<client>/<mission>/input/` (fichiers fournis), `work/<ref>/` (produits par chaque sous-tâche),
  `output/` (livrables validés : `livrable.md` + fichiers des sous-tâches validées), archive zip des livrables.
  - Entrées : formulaire du tableau de bord (fichiers joints), bouton « Ajouter des fichiers » avant lancement,
    API multipart (`POST /api/missions/` avec `files`, `POST /api/missions/{id}/files/upload/`),
    ligne de commande : `manage.py run_mission "…" --input ./dossier --domain documents --client acme`.
  - Le plan indique pour chaque sous-tâche les fichiers lus (`inputs`) et produits (`outputs`), modifiables avant validation.
  - Lecture : PDF → texte (pdfplumber) pour un modèle de texte, ou pages en images (pypdfium2, `MAX_VISION_PAGES`)
    pour un modèle de vision (`vision: true` : glm-ocr, minicpm-v4.5) ; fichiers texte et images.
  - Écriture : un agent qui doit produire des fichiers répond en JSON (format imposé à Ollama et à Claude), avec repli
    texte si le JSON est invalide ; Claude relit aussi le contenu des fichiers produits.
- **Outils sans IA** (panier `tool`, `orchestrator/tools.py`), essayés **avant** les modèles pour les types qu'ils couvrent,
  sans relecture (mécaniques), dans la file `celery` : `tool:pdf_text` (texte des PDF natifs, pdfplumber — PyMuPDF
  écarté car sous AGPL) et `tool:pdf_ocr` (OCRmyPDF + Tesseract fra/eng, présents dans l'image Docker). Ordre :
  modèle forcé → outils → modèle préféré de l'agent → chaîne de repli.

Essai réel (sous Docker) : facture native → `pdf_text` en 34 ms ; facture scannée → `pdf_text` échoue (pas de texte),
`pdf_ocr` réussit en ~1 s ; `glm-ocr` lit la même page en ~1 s ; `qwen3.5:9b` structure les champs en JSON exact en ~21 s.

## Missions de référence (mesure de la qualité)

Jeux de missions types par domaine, versionnés dans `backend/config/benchmarks/<domaine>/<cas>/` : `case.yaml`
(consigne, résultat attendu, plan fixe facultatif), `input/` (fichiers fixes), résultat attendu (`expected.json`).

```bash
manage.py run_benchmark documents                  # avec relecture et assemblage par Claude
manage.py run_benchmark documents --no-review      # modèles et outils seuls (sans Claude)
manage.py run_benchmark documents --planner        # plan demandé à Claude au lieu du plan fixe
```

Pour chaque exécution : score (JSON comparé champ par champ, montants et dates normalisés ; texte libre noté par
Claude de 0 à 10), coût, durée, corrections, modèles utilisés par sous-tâche, écarts relevés, et écart avec
l'exécution précédente. Historique : `GET /api/benchmarks/?domain=&case=`.

Cas fourni : **documents/factures** — 5 factures (3 natives, 2 scannées), 35 champs. Mesures sur la RTX 3060
(`--no-review`) : `qwen3.5:9b` 100 % en 11 s ; `qwen2.5-coder:14b` 100 % en 48 s.

## Journal et coûts

Chaque appel (plan, exécution, relecture, reprise) est enregistré avec prompt, réponse, jetons, coût, durée et
verdict de relecture ; les clés API y sont masquées. Les dépenses affichées sont calculées depuis ce journal.
Vue Journal : filtres, détail, export CSV / JSONL. Tableau de bord : performance par modèle (24 h / 30 jours),
dont le taux de correction demandé par Claude, pour ajuster le routage.

## Interface

- **Tableau de bord** : nouvelle mission (texte + budget), liste des missions, état du GPU vu par Ollama
  (modèles chargés, VRAM), dépenses des missions du jour par panier.
- **Mission** : plan modifiable avant validation (type, consigne, critères, sensibilité, exécutant forcé ;
  les modèles cloud sont désactivés pour une sous-tâche sensible), puis kanban mis à jour en direct par WebSocket
  (`/ws/missions/<id>/`), avec résultat, corrections demandées par Claude et erreurs.
- **Paniers** : modèles des trois paniers, activation, coûts $/M jetons, priorité, ajout et retrait.

## API

| Méthode | URL | Rôle |
| --- | --- | --- |
| GET/POST | `/api/missions/` | lister / créer une mission (le plan est demandé à Claude) |
| GET | `/api/missions/{id}/` | mission, sous-tâches, dépense |
| POST | `/api/missions/{id}/run/` | valider le plan et lancer |
| POST | `/api/missions/{id}/replan/` | redemander un plan |
| PATCH | `/api/subtasks/{id}/` | forcer un modèle, modifier consigne / type / sensibilité (avant lancement) |
| GET/POST/PATCH/DELETE | `/api/models/` | gérer les paniers de modèles |
| GET | `/api/auth/csrf/` · `/api/auth/me/` | cookie CSRF ; utilisateur connecté (`is_admin`) |
| POST | `/api/auth/login/` · `/api/auth/logout/` | connexion (CSRF exigé, essais limités) ; déconnexion |
| POST/DELETE | `/api/auth/token/` | créer / révoquer son jeton d'API |
| GET | `/api/dashboard/` | compteurs, missions actives, dépenses du jour (les siennes ; tout pour un admin), état du GPU |
| WS | `/ws/missions/{id}/` | flux en direct : événements `subtask` et `mission` |
| PATCH | `/api/missions/{id}/` | modifier le budget |
| POST | `/api/missions/{id}/retry_failed/` | relancer les sous-tâches en échec ou bloquées |
| POST | `/api/subtasks/{id}/retry/` | relancer une sous-tâche (reprise à la relecture si un résultat existe) |
| GET/PUT | `/api/routing/` | règles, repli, budget par défaut, état des clés (présence seulement) |
| GET | `/api/calls/` · `/api/calls/{id}/` | journal des appels (filtres `mission`, `role`, `basket`, `ok`, `q`) |
| GET | `/api/calls/export/?fmt=csv\|jsonl` | export du journal filtré |
| GET | `/api/stats/` | indicateurs 24 h / 30 j par panier, rôle et modèle |
| GET/POST/PATCH/DELETE | `/api/agents/` | bibliothèque d'agents |
| GET | `/api/missions/{id}/files/` | fichiers de la mission (input, work, output) |
| GET | `/api/missions/{id}/files/download/?path=…` | télécharger (`&inline=1` pour afficher) ; chemins hors mission refusés |
| POST | `/api/missions/{id}/files/upload/` | ajouter des fichiers d'entrée (multipart `files`, avant lancement) |
| GET | `/api/missions/{id}/files/zip/?area=output` | archive zip des livrables (ou `input`, `work`) |
| GET/POST/PATCH/DELETE | `/api/domains/` · `/api/clients/` | domaines métier (`preferred` = ids ordonnés) et clients |

## Version démo (Docker, données fictives)

Une pile de démonstration indépendante (projet `harness-demo`, port 8095, volumes séparés) avec des données fictives
générées par Python : factures PDF natives et scannées, contrats, photos produit, tickets de caisse, compte rendu de
réunion, plus les valeurs attendues (`demo/data/attendu/`). Une mission préchargée sert de plan B hors ligne.

```bash
./demo/run-demo.sh up       # génère demo/data, construit et démarre la pile, affiche adresse et identifiants
./demo/run-demo.sh bench    # benchmark Documents dans le conteneur (appelle Claude)
./demo/run-demo.sh down     # arrêt ; `reset` supprime aussi les volumes et demo/data
```

- Générateur : `demo/generate_fake_data.py` (reproductible : même graine, mêmes fichiers). Hors Docker :
  `pip install -r demo/requirements.txt && python demo/generate_fake_data.py --out demo/data`.
- Identifiants aléatoires créés au premier lancement dans `demo/.env.demo` (hors dépôt) ; clé Claude facultative.
- Prérequis : Docker, Ollama sur l'hôte (`OLLAMA_HOST=0.0.0.0`) avec `glm-ocr`, `qwen3.5:9b`, `minicpm-v4.5`.
- Déroulé de la présentation : [`docs/demo-scenario.md`](docs/demo-scenario.md).
