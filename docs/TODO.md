# TODO — Harness

Légende : `[x]` fait · `[~]` en cours · `[ ]` à faire.
Mis à jour à chaque étape terminée et inclus dans chaque commit. Voir aussi `docs/HANDOFF.md`.

## Étape 1 — Arborescence et dépendances
- [x] Arborescence `backend/` + `frontend/`, liste des dépendances validée
- [x] Ollama sur l'hôte : `extra_hosts` host.docker.internal, `OLLAMA_URL` dans `.env.example`, `OLLAMA_HOST=0.0.0.0` dans le README

## Semaine 1 — Noyau (commit f84bb46)
- [x] Projet Django `harness`, app `orchestrator` : AIModel, Mission, SubTask
- [x] Adaptateurs Claude (API Messages, sorties JSON structurées, repli serveur) et OpenAI-compatible (Ollama, OpenRouter)
- [x] Routeur YAML relu à chaud, repli local → cloud → claude, règle « sensitive → jamais cloud »
- [x] Plan JSON, exécution, relecture par Claude (2 corrections max puis reprise)
- [x] Tâches Celery : file `gpu` (concurrence 1) et file `celery`
- [x] API DRF, commandes `run_mission` (séquentielle) et `seed_models`
- [x] Tests pytest avec mocks, Dockerfile, docker-compose, Nginx

## Semaine 2 — Interface et temps réel (commit 5c22f66)
- [x] Django Channels : WebSocket `/ws/missions/<id>/`, notifications à chaque changement d'état
- [x] Endpoint `/api/dashboard/` (missions actives, dépenses du jour, VRAM via Ollama)
- [x] Vue 3 : tableau de bord, vue mission (plan modifiable puis kanban en direct), paniers
- [x] Robustesse : clé Anthropic absente, erreurs inattendues, tâche Celery redistribuée
- [x] Testé dans le navigateur avec Ollama réel

## Semaine 3 — Routage, coûts, journal
- [x] `backend/config/routing.yaml` source de vérité : règles, repli, budget par défaut, paniers (synchro fichier ↔ base)
- [x] Journal des appels `CallLog` (prompt, réponse, jetons, coût, durée, verdict), secrets masqués
- [x] Dépenses calculées depuis le journal ; budget bloquant avant chaque appel payant
- [x] API : `/api/routing/`, `/api/calls/` (+ export CSV/JSONL), `/api/stats/`, relance de sous-tâche, budget modifiable
- [x] Tests backend de la semaine 3 (126 pytest)
- [x] Docker : `backend/config/` monté en lecture-écriture (uid 1000 côté hôte et conteneur)
- [x] Interface : vue Réglages (règles, repli, budget par défaut, état des clés)
- [x] Interface : vue Journal (filtres, détail, pagination, export CSV/JSONL)
- [x] Interface : statistiques par modèle sur le tableau de bord (`/api/stats/`, 24 h / 30 jours)
- [x] Interface : vue mission — budget modifiable, bouton « Relancer » par sous-tâche et « Relancer les échecs », lien vers le journal de la mission
- [x] Tests Vitest des nouvelles vues (19 Vitest)
- [x] Contexte Ollama par modèle (`num_ctx` dans routing.yaml, mesuré sur la RTX 3060 : qwen3.5:9b 64k, qwen2.5-coder:14b 16k) ; API native Ollama, réflexion coupée (`OLLAMA_THINK=false`)
- [x] Vérification dans le navigateur (Docker) : budget, relance, journal, export, réglages, paniers → routing.yaml
- [x] README, commit de fin de semaine 3

## Semaine 4 — Extensions (commit « Semaine 4 »)
- [x] Connecteur ComfyUI (`comfy:<workflow>`, marqueurs `{{prompt}}` / `{{seed}}`), types média réservés à ComfyUI, fichiers dans `artifacts/<client>/<mission>/work/`, bascule GPU Ollama ↔ ComfyUI, état au tableau de bord, fichiers de mission (liste, aperçu, téléchargement sécurisé) — testé avec un ComfyUI simulé
- [x] **ComfyUI réel sur l'hôte** (choix de l'utilisateur) : v0.47.1 dans `~/ComfyUI`, PyTorch cu126 (pilote 550 OK), service systemd utilisateur écoutant 127.0.0.1 et 172.17.0.1 ; Z-Image-Turbo int8 + encodeur Qwen3 4B fp8 + VAE (11,3 Go, tailles vérifiées) ; workflow `z-image-turbo.json`, modèle `comfy:z-image-turbo`, agent `image-maker` ; ~35 s par image ; bascule GPU vérifiée dans les deux sens
- [x] Vidéo et musique (l'utilisateur a libéré de l'espace : 52 Go libres sur /home avant, 26 Go après) : Wan 2.2 TI2V 5B (16,9 Go) → `comfy:wan22-video`, MP4 1280×704 5 s en ~16 min ; ACE-Step 1.5 turbo (9,3 Go) → `comfy:ace-step-music`, MP3 30 s en ~6 s ; agents `video-maker` et `music-maker` ; lecteurs vidéo et audio dans la vue mission ; tailles des fichiers vérifiées
- [x] Bibliothèque d'agents (format `.claude/agents/*.md`), commandes `import_agents` / `export_agents` (`--if-empty` au démarrage), 7 agents d'exemple dans `backend/config/agents/`, vue Agents, agent modifiable dans le plan
- [x] Exécution parallèle respectant `depends_on` (résultats transmis, cycles refusés, mission en pause si une dépendance échoue, reprise par relance), assemblage final par Claude (`role="assemble"`, repli : résultats mis bout à bout), livrable affiché
- [x] Pile complète vérifiée sous Docker avec ComfyUI sur l'hôte : mission image (ComfyUI) puis texte (Ollama) dans la file `gpu`, image affichée dans la vue mission

## Semaine 5 — Domaines, fichiers, outils, authentification, qualité (ajouts du cahier du 2026-12-02)

> Les points marqués ⚠ modifient du code déjà livré ; leurs arbitrages (A1–A8) sont tranchés par le cahier des charges (voir plus bas).
>
> **Ordre fixé par le cahier (« Priorités après la semaine 4 ») : un domaine de bout en bout avant d'en ouvrir d'autres.**
> - **P1 — FAIT** (2026-12-03). Domaine Documents (PDF) : dépôt de PDF, outils classiques (PyMuPDF, OCRmyPDF), un modèle local pour comprendre et
>   structurer, relecture par Claude, livrable dans `output/` → sous-ensemble de « Domaines », « Fichiers » et « Outils ».
> - P2 — Sécurité et qualité : authentification, missions de référence.
> - P3 — Domaines supplémentaires : visuels produits avec ComfyUI, puis les autres.
> - Plus tard : découverte des modèles sur Hugging Face, exécution en parallèle avancée.
>
> Paniers recommandés par domaine : tableau du cahier (section 3, « Paniers recommandés par domaine »). Pour Documents,
> déjà installés : glm-ocr, PaddleOCR-VL 1.6, minicpm-v4.5, bge-m3 (embedding). À tester sur les missions de référence avant activation.

### Domaines métier (P1 pour Documents, P3 pour les autres)
- [x] Modèles `Client`, `Domain`, `DomainModel` (agents, modèles préférés dans l'ordre, règles, confidentialité) ; API `/api/clients/`, `/api/domains/` ; `import_domains` (`--if-empty` au démarrage) ; domaine `documents` versionné dans `backend/config/domains/`
- [x] Client et domaine sur `Mission` (client « default » si absent ; non modifiables après création)
- [x] Interface : sélecteur client (+ nouveau client) et domaine à la création de mission ; page Domaines (règles, agents, préférences ordonnées, données locales)
- [x] Modèles de mission prêts à l'emploi par domaine : clé `templates` du YAML (champ `Domain.templates`, validé par l'API), 4 modèles pour Documents (facture → JSON, résumé, OCR d'un scanné, texte brut) ; sélecteur à la création de mission (pré-remplit la demande, indique les fichiers à joindre), liste en lecture seule sur la page Domaines
- [x] Domaines de départ P1 : **Documents fait et testé réellement** (2 factures, outils + glm-ocr + qwen3.5) ; Visuels produits et Code restent à faire (P3)
- [x] Planification limitée aux agents du domaine ; outils et fichiers fournis au planificateur
- [x] Règles et modèles préférés du domaine prioritaires sur `routing.yaml` ; domaine sans cloud → jamais OpenRouter

### Entrées et sorties de fichiers (P1)
- [x] Espace de travail par mission (`input/`, `work/<ref>/`, `output/`), chemins vérifiés (client « default » dans le chemin en attendant)
- [x] Portes d'entrée : interface (fichiers joints à la création, ajout avant lancement), API DRF multipart, `run_mission --input <dossier> --domain --client`
- [x] Lecture : PDF → texte (pdfplumber) ou pages en images pour un modèle de vision (pypdfium2, `MAX_VISION_PAGES`), images, fichiers texte ; textes longs coupés (`FILE_TEXT_CHARS`)
- [x] Vue mission : fichiers par zone (entrées, travail, livrables), aperçu, téléchargement, bouton « Livrables (.zip) »
- [x] Livrables validés copiés dans `output/` (`livrable.md` + fichiers des sous-tâches validées)
- [x] Fichiers clients jamais envoyés au cloud quand le domaine l'interdit (domaine sans cloud = toutes ses sous-tâches confidentielles)
- [x] Plan : `inputs` / `outputs` par sous-tâche (chemins nettoyés), modifiables avant validation
- [x] Résultat d'un agent en JSON avec fichiers (format JSON imposé à Ollama et Claude), repli texte ; Claude relit aussi le contenu des fichiers

### Découverte et installation des modèles locaux (plus tard)
- [ ] Recherche Hugging Face (GGUF) et bibliothèque Ollama, filtres tâche / licence / taille / famille ; familles préférées par domaine (réglables) ⚠ A7
- [ ] Filtre matériel : modèles et quantifications tenant dans 12 Go de VRAM avec marge pour le contexte
- [ ] Courte liste de 3 à 5 modèles classée par Claude (usage, taille, quantification, licence, justification)
- [ ] Bouton « Télécharger » : `ollama pull` (ou `hf.co/<dépôt>:<quantification>`) via l'API Ollama, barre de progression ; rien sans clic
- [ ] Modèle installé ajouté au panier local du domaine, désactivé ; activation après un test rapide
- [ ] Page Paniers : suppression d'un modèle d'Ollama et espace disque utilisé
- [ ] Un seul serveur local (Ollama), pas de LM Studio

### Outils classiques (sans modèle d'IA) (P1 : PyMuPDF, OCRmyPDF ; le reste ensuite)
- [x] Exécutant de type « outil » (panier `tool`, `orchestrator/tools.py`), rattachable aux domaines via leurs modèles préférés ; pas de relecture Claude (mécanique) ; file `celery`
- [x] Ordre du routeur : outil → local → cloud → Claude (outil seulement pour les types qu'il couvre)
- [x] Outils de départ pour P1 : `pdf_text` (pdfplumber, MIT — PyMuPDF écarté car AGPL) et `pdf_ocr` (OCRmyPDF + Tesseract fra/eng) faits. Hors P1, à faire ensuite : Docling / Camelot, rembg / Pillow, ImageMagick, ffmpeg, ruff / black / pytest
- [x] Liste des outils fournie au planificateur, à choisir en priorité pour les étapes mécaniques
- [ ] Suggestion d'un paquet Python par Claude, installation validée par l'utilisateur ⚠ A5

### Authentification (P2) — fait (commit « P2 : authentification »)
- [x] Connexion identifiant + mot de passe (authentification Django), obligatoire pour l'interface et l'API ; essais limités (10/min)
- [x] Sessions pour l'interface Vue (CSRF), jeton DRF pour l'API ; `run_mission --user` sur le serveur
- [x] Missions visibles par leur seul propriétaire (sous-tâches, journal, fichiers, tableau de bord) ; administrateurs : paniers, domaines, agents, réglages
- [x] WebSocket : refusé sans session (code 4403) et limité aux missions de l'utilisateur
- [x] Premier administrateur depuis `.env` (`ensure_admin`), missions existantes attribuées ; page de connexion, menu selon le rôle
- [x] Interface en réseau local uniquement ; accès distant via VPN (documenté dans le README)
- [x] Interface /admin stylée en production (WhiteNoise + `collectstatic`)

### Missions de référence (P2) — fait
- [x] Jeu de missions types par domaine (`backend/config/benchmarks/`) : cas documents/factures (5 factures dont 2 scannées, 35 champs attendus), plan fixe facultatif
- [x] Commande `run_benchmark <domaine>` (`--case`, `--no-review` sans Claude, `--planner`, `--user`)
- [x] Score (JSON champ par champ normalisé ; texte libre noté par Claude), coût, durée, corrections, modèles utilisés, écarts
- [x] Historique (`BenchmarkRun`, `GET /api/benchmarks/`) et écart avec l'exécution précédente ; mesures réelles : qwen3.5:9b 100 % / 11 s, qwen2.5-coder:14b 100 % / 48 s
- [ ] Interface : page « Qualité » (historique, comparaison) — non faite, l'API et la commande suffisent pour l'instant

### Nettoyage conseillé par le cahier (machine hôte, à faire par l'utilisateur)
- [ ] Garder un seul modèle d'embedding (bge-m3) ; Qwen3-Embedding:0.6b et embeddinggemma supprimables si bge-m3 convient

### Arbitrages A1–A8 — tranchés par le cahier des charges (relu le 2026-12-02 à la demande de l'utilisateur : « relis le cahier de charge et continue »)
- [x] **A1** — Domaines **en base** (`Client`, `Domain` liés aux agents, aux modèles par panier avec ordre de préférence et aux règles ; page de gestion). Les règles du domaine priment sur `routing.yaml`, qui reste le réglage global par défaut. Domaines d'exemple versionnés dans `backend/config/domains/` (import comme les agents).
- [x] **A2** — « Données client : local uniquement » = jamais OpenRouter ; Claude relit (le cahier, P1 : « relecture par Claude »). Décision (a) maintenue.
- [x] **A3** — Exécutant de type **outil** (fonction Python déclarée), essayé avant le local : ordre outil → local → cloud → Claude.
- [x] **A4** — Fichiers d'entrée / sortie dans le plan ; résultat d'agent en JSON avec fichiers ; **repli texte** si le JSON est invalide (petits modèles).
- [x] **A5** — Reporté (« plus tard » : découverte). Proposition gardée : ajout à `requirements-tools.txt` + reconstruction de l'image.
- [x] **A6** — Client et domaine sur chaque mission, avec valeurs par défaut (« default », « general ») pour ne rien casser.
- [x] **A7** — Reporté (« plus tard »). Proposition gardée : recherche sur Hugging Face uniquement.
- [x] **A8** — Authentification en P2 selon le cahier (sessions interface, jeton API et CLI, propriétaire des missions, admin pour paniers / domaines / réglages). Missions existantes attribuées au premier administrateur.

## Version démo (2026-12-03)
- [x] Générateur de données fictives `demo/generate_fake_data.py` (reproductible, octet pour octet) : 8 factures (5 natives, 3 scans), 2 contrats, 6 photos produit, 2 tickets de caisse, 1 compte rendu, valeurs attendues en JSON
- [x] Pile Docker de démo indépendante `docker-compose.demo.yml` (projet `harness-demo`, port 8095, volumes séparés), pilotée par `demo/run-demo.sh` (up, info, data, bench, logs, down, reset) ; identifiants aléatoires dans `demo/.env.demo`
- [x] Commande `seed_demo` : clients fictifs, utilisatrice sans droits, mission préchargée (plan B hors ligne, signalée comme préchargée, sans lignes de journal) ; 5 tests
- [x] Scénario `docs/demo-scenario.md` (7 actes, 4 segments facultatifs, plan B, limites)
- [x] Vérifié : démarrage de la pile, connexion, mission préchargée, isolation des comptes, `up` rejoué sans doublon, OCR Tesseract des 3 scans (7 champs sur 7)
- [ ] **Répétition complète des actes 3 et 5** (mission en direct avec Claude et Ollama dans cette pile) : non faite, il faut une clé dans `demo/.env.demo` et un GPU utilisé par Ollama

## Problèmes connus
> Rapport détaillé des essais réels du 2026-12-03 : `docs/rapport-tests-domaines.md`.

- Port 8080 occupé sur cette machine par `as_shoppy_frm_v2-nginx-1` : régler `WEB_PORT` dans `.env` (testé sur 8095).
- Pas de HTTPS dans la pile : réseau local uniquement (ou VPN). Les cookies de session ne sont pas marqués `Secure`.
- Claude testé en réel le 2026-12-03 (clé dans `.env`) : planification, exécution, relecture, reprise, assemblage et notation OK (benchmark documents/factures : 100 %, ≈ 0,06 $ par exécution, 0,055 $ par plan). OpenRouter : toujours jamais testé (pas de clé).
- `run` lance toutes les sous-tâches sans attendre leurs dépendances (prévu semaine 4) ; la ligne de commande respecte l'ordre.
- Le budget est vérifié avant chaque appel : un seul appel peut le dépasser légèrement.
- VRAM affichée : modèles Ollama + VRAM vue par ComfyUI quand il est joignable.
- `nvidia-container-toolkit` absent de l'hôte : le service `comfyui` (profil `comfy`) ne peut pas accéder au GPU ; ComfyUI tourne donc sur l'hôte. Pilote NVIDIA 550 (CUDA 12.4) : PyTorch cu126 fonctionne (compatibilité mineure CUDA 12 vérifiée).
- **Pilote NVIDIA 550 trop ancien pour `comfy_kitchen`** (noyaux CUDA compilés pour un runtime plus récent) : la génération des « codes audio » d'ACE-Step échoue (« CUDA driver version is insufficient ») ; contournée en les désactivant dans `ace-step-music.json` → musique plus faible (moyenne −35 dB) avec une fin presque silencieuse sur le test. Correction : pilote ≥ 570 (sudo, à faire par l'utilisateur), puis remettre `generate_audio_codes: true`.
- Vidéo Wan 2.2 : ~16 min par clip de 5 s en 720p, pendant lesquelles la file `gpu` est occupée (aucune tâche locale ne passe). Réduire `width` / `height` / `length` dans `wan22-video.json` pour aller plus vite. Le test en français a donné deux chats au lieu d'un : consignes à rédiger en anglais (indiqué dans la description des agents).
- ComfyUI garde aussi sa propre copie des images dans `~/ComfyUI/output/harness/` (pas d'API de suppression) : à nettoyer de temps en temps.
- Espace disque : 26 Go libres sur /home après l'installation de ComfyUI et des modèles image, vidéo et musique (8,1 Go d'environnement Python + 37,5 Go de modèles).
- Résultats ComfyUI validés sans relecture par Claude (pas de texte à relire) ; validation visuelle par Claude prévue avec le domaine Visuels produits (P3).
- Avant un job ComfyUI, tous les modèles Ollama chargés sont déchargés, y compris ceux d'autres applications de l'hôte.
- Espace de fichiers rangé par client de la mission (`artifacts/<client>/<mission>/`) ; un changement de client est impossible après création, donc pas de déplacement de fichiers.
- Statut « rejetée » prévu (F5) mais pas encore réglable à la main.
- La publication dans `output/` (mission complète lancée depuis l'interface, plan de Claude puis exécution) n'a pas encore été vérifiée en réel : seuls le plan réel et le benchmark (plan fixe) l'ont été.
- **Ollama tourne à 100 % sur le CPU** (constaté le 2026-12-03 : `ollama ps`, même `ministral-3:3b`, VRAM utilisée 0,7 Go, Ollama 0.40.4 avec runners cuda_v12/v13 sur pilote 550) : le benchmark est passé de 11 s à ~25 min, avec des ReadTimeout à 600 s. Cause probable : pilote NVIDIA trop ancien (non vérifiée, les journaux d'Ollama demandent sudo). À revérifier après la mise à jour du pilote.
- Hors Docker, `COMFY_URL` / `OLLAMA_URL` du `.env` pointent vers `host.docker.internal` (introuvable) : les exporter avant de lancer une commande sur l'hôte.
- Le domaine « Documents » préfère glm-ocr (OCR) dans le panier local ; pour l'extraction JSON, c'est l'agent `extractor` (qwen3.5:9b) qui passe en premier. Ajuster si besoin dans la page Domaines.
- `CLAUDE.md` (et la demande du 2026-12-02) citent `docs/cahier-des-charges.md`, mais le fichier s'appelle `docs/Cahier des charges — Orchestrateur multi-agents Claude.md` (renommer l'un ou l'autre).
- La réécriture de `routing.yaml` par l'interface remplace les commentaires du fichier par des commentaires standard.
- Ollama peut garder plusieurs modèles chargés (keep_alive 5 min) ; il libère lui-même la VRAM quand un modèle plus gros arrive, au prix d'un rechargement. À encadrer en semaine 4 avec ComfyUI (`keep_alive: 0`).
- Contexte au-delà des valeurs mesurées : Ollama déborde sur le CPU (beaucoup plus lent) sans erreur ; mesurer chaque nouveau modèle (README).
- Modèle retiré de `routing.yaml` : désactivé en base, jamais supprimé (historique du journal conservé).
