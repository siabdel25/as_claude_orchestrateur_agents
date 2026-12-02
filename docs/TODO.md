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

> Les points marqués ⚠ modifient du code déjà livré : ils attendent l'arbitrage de l'utilisateur
> (voir « À arbitrer avant la semaine 5 » ci-dessous) avant toute modification du code.
>
> **Ordre fixé par le cahier (« Priorités après la semaine 4 ») : un domaine de bout en bout avant d'en ouvrir d'autres.**
> - P1 — Domaine Documents (PDF) : dépôt de PDF, outils classiques (PyMuPDF, OCRmyPDF), un modèle local pour comprendre et
>   structurer, relecture par Claude, livrable dans `output/` → sous-ensemble de « Domaines », « Fichiers » et « Outils ».
> - P2 — Sécurité et qualité : authentification, missions de référence.
> - P3 — Domaines supplémentaires : visuels produits avec ComfyUI, puis les autres.
> - Plus tard : découverte des modèles sur Hugging Face, exécution en parallèle avancée.
>
> Paniers recommandés par domaine : tableau du cahier (section 3, « Paniers recommandés par domaine »). Pour Documents,
> déjà installés : glm-ocr, PaddleOCR-VL 1.6, minicpm-v4.5, bge-m3 (embedding). À tester sur les missions de référence avant activation.

### Domaines métier (P1 pour Documents, P3 pour les autres)
- [ ] Modèles `Client` et `Domain` (agents, modèles par panier avec ordre de préférence, règles, workflows, modèles de mission prêts à l'emploi)
- [ ] Champ `domain` (et client) sur `Mission` ⚠ A6
- [ ] Interface : sélecteur client + domaine à la création de mission ; page de gestion des domaines
- [ ] Modèles de mission prêts à l'emploi par domaine
- [ ] Domaines de départ : Documents, Visuels produits, Code (choix des modèles à tester sur la RTX 3060)
- [ ] Planification limitée aux agents, modèles et outils du domaine ⚠ A1
- [ ] Règles de routage et de confidentialité du domaine prioritaires sur `routing.yaml` ⚠ A1, A2

### Entrées et sorties de fichiers (P1)
- [ ] Espace de travail par mission : `artifacts/<client>/<mission_id>/{input,work,output}/`, chemins vérifiés (aucune sortie du dossier)
- [ ] Portes d'entrée : dépôt de fichiers dans l'interface et l'API DRF ; `run_mission --input <dossier>`
- [ ] Lecture : PDF → texte ou images de pages (modèle de vision), images telles quelles, découpage des gros documents
- [ ] Vue mission : liste des fichiers d'entrée et de sortie, aperçu, téléchargement, archive zip du livrable
- [ ] Livrables validés par Claude copiés dans `output/`
- [ ] Fichiers clients jamais envoyés au cloud quand le domaine l'interdit ⚠ A2
- [ ] Plan : fichiers d'entrée et de sortie attendus par sous-tâche ⚠ A4
- [ ] Résultat d'un agent en JSON avec liste de fichiers à créer dans `work/` ⚠ A4

### Découverte et installation des modèles locaux (plus tard)
- [ ] Recherche Hugging Face (GGUF) et bibliothèque Ollama, filtres tâche / licence / taille / famille ; familles préférées par domaine (réglables) ⚠ A7
- [ ] Filtre matériel : modèles et quantifications tenant dans 12 Go de VRAM avec marge pour le contexte
- [ ] Courte liste de 3 à 5 modèles classée par Claude (usage, taille, quantification, licence, justification)
- [ ] Bouton « Télécharger » : `ollama pull` (ou `hf.co/<dépôt>:<quantification>`) via l'API Ollama, barre de progression ; rien sans clic
- [ ] Modèle installé ajouté au panier local du domaine, désactivé ; activation après un test rapide
- [ ] Page Paniers : suppression d'un modèle d'Ollama et espace disque utilisé
- [ ] Un seul serveur local (Ollama), pas de LM Studio

### Outils classiques (sans modèle d'IA) (P1 : PyMuPDF, OCRmyPDF ; le reste ensuite)
- [ ] Exécutant de type « outil » : fonction Python déclarée (entrées, sorties, type de tâche), rattachée à un ou plusieurs domaines ⚠ A3
- [ ] Ordre du routeur : outil → local → cloud → Claude ⚠ A3
- [ ] Outils de départ : PyMuPDF / pdfplumber, OCRmyPDF / Tesseract, Docling / Camelot, rembg / Pillow, ImageMagick, ffmpeg, ruff / black / pytest
- [ ] Liste des outils du domaine fournie au planificateur, choisis en priorité pour les étapes mécaniques
- [ ] Suggestion d'un paquet Python par Claude, installation validée par l'utilisateur ⚠ A5

### Authentification (P2) ⚠ A8
- [ ] Connexion identifiant + mot de passe (authentification Django), obligatoire pour l'interface et l'API
- [ ] Sessions pour l'interface Vue, jeton pour l'API et la ligne de commande
- [ ] Missions visibles par leur seul propriétaire ; rôle administrateur pour paniers, domaines et réglages
- [ ] WebSocket : connexion refusée sans session, et seulement pour les missions de l'utilisateur
- [ ] Interface en réseau local uniquement ; accès distant via VPN, jamais exposée sur Internet (documentation)

### Missions de référence (P2)
- [ ] Jeu de missions types par domaine : fichiers d'entrée fixes et résultat attendu (ex. 5 factures PDF et champs à extraire)
- [ ] Commande `run_benchmark <domaine>` (modèles et outils choisis)
- [ ] Par exécution : score de qualité (comparaison au résultat attendu, notée par Claude pour le texte libre), coût, durée, nombre de corrections
- [ ] Historique des résultats pour comparer avant / après un changement de modèle ou de routage

### Nettoyage conseillé par le cahier (machine hôte, à faire par l'utilisateur)
- [ ] Garder un seul modèle d'embedding (bge-m3) ; Qwen3-Embedding:0.6b et embeddinggemma supprimables si bge-m3 convient

### À arbitrer avant la semaine 5 (modifient l'existant)
- [ ] **A1 — Où vivent les domaines, et qui fait foi ?** Aujourd'hui `routing.yaml` fait foi pour les règles et les paniers (semaine 3). Les règles et les modèles par domaine « priment sur routing.yaml » et sont gérés dans une page : en base, en YAML (un fichier par domaine ?), ou les deux ? Impacte `routing_config.py`, `router.candidates`, le prompt du planificateur.
- [ ] **A2 — « Données client : local uniquement » exclut-il aussi Claude ?** Décision actuelle (a) : « sensitive » interdit seulement OpenRouter, Claude reste autorisé (plan, relecture, reprise). Si un domaine interdit toute sortie de la machine, qui relit (relecture manuelle, ou relecture par un modèle local) ?
- [ ] **A3 — L'outil devient-il un 4ᵉ panier ?** Impacte l'énumération `Basket`, l'ordre de repli par défaut, `routing.yaml`, la page Paniers, les statistiques, et le choix de file Celery (un outil GPU comme rembg doit-il passer par la file `gpu` ?).
- [ ] **A4 — Format du plan et des résultats.** Ajouter les fichiers d'entrée / sortie au schéma du plan et passer le résultat des agents en JSON avec fichiers change `PLAN_SCHEMA`, le prompt exécutant et la lecture des résultats. Risque : les petits modèles locaux produisent un JSON peu fiable (prévoir un mode texte de repli ?).
- [ ] **A5 — Installer des paquets Python depuis l'interface.** `pip install` à chaud dans un conteneur n'est ni reproductible ni sûr (dépendances non vérifiées, perdu au rebuild). Proposition : Claude suggère, l'utilisateur valide, le paquet est ajouté à `requirements-tools.txt` puis l'image est reconstruite.
- [ ] **A6 — Client et domaine obligatoires ?** Les missions et l'API actuelles n'en ont pas. Proposition : champs facultatifs avec un domaine « Général » par défaut, pour ne rien casser.
- [ ] **A8 — Authentification.** Touche toute l'API (permissions sur chaque vue), le WebSocket (contrôle de session et de propriétaire), la commande `run_mission` (jeton ou utilisateur), l'interface (page de connexion, CSRF) et tous les tests. Questions : propriétaire attribué aux missions existantes (premier administrateur ?) ; jeton DRF simple (`TokenAuthentication`) suffisant pour l'API et la ligne de commande ?
- [ ] **A7 — Recherche dans la bibliothèque Ollama.** Ollama n'offre pas d'API publique de recherche dans sa bibliothèque (seule l'API Hugging Face est documentée pour cela). Accepter de ne chercher que sur Hugging Face (GGUF installables via `hf.co/...`) ?

## Problèmes connus
- Port 8080 occupé sur cette machine par `as_shoppy_frm_v2-nginx-1` : régler `WEB_PORT` dans `.env` (testé sur 8095).
- API sans authentification : acceptable en réseau local uniquement — prévue en semaine 5 (P2, A8).
- Aucun appel réel à Claude ni à OpenRouter testé (pas de clés) ; tout est simulé dans les tests.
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
- Espace de fichiers : client « default » en attendant les clients (semaine 5, A6).
- Admin Django sans styles en production (fichiers statiques non servis).
- Statut « rejetée » prévu (F5) mais pas encore réglable à la main.
- `CLAUDE.md` (et la demande du 2026-12-02) citent `docs/cahier-des-charges.md`, mais le fichier s'appelle `docs/Cahier des charges — Orchestrateur multi-agents Claude.md` (renommer l'un ou l'autre).
- La réécriture de `routing.yaml` par l'interface remplace les commentaires du fichier par des commentaires standard.
- Ollama peut garder plusieurs modèles chargés (keep_alive 5 min) ; il libère lui-même la VRAM quand un modèle plus gros arrive, au prix d'un rechargement. À encadrer en semaine 4 avec ComfyUI (`keep_alive: 0`).
- Contexte au-delà des valeurs mesurées : Ollama déborde sur le CPU (beaucoup plus lent) sans erreur ; mesurer chaque nouveau modèle (README).
- Modèle retiré de `routing.yaml` : désactivé en base, jamais supprimé (historique du journal conservé).
