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

## Semaine 3 — Routage, coûts, journal (en cours)
- [x] `backend/config/routing.yaml` source de vérité : règles, repli, budget par défaut, paniers (synchro fichier ↔ base)
- [x] Journal des appels `CallLog` (prompt, réponse, jetons, coût, durée, verdict), secrets masqués
- [x] Dépenses calculées depuis le journal ; budget bloquant avant chaque appel payant
- [x] API : `/api/routing/`, `/api/calls/` (+ export CSV/JSONL), `/api/stats/`, relance de sous-tâche, budget modifiable
- [x] Tests backend de la semaine 3 (126 pytest)
- [x] Docker : `backend/config/` monté en lecture-écriture (uid 1000 côté hôte et conteneur)
- [x] Interface : vue Réglages (règles, repli, budget par défaut, état des clés)
- [x] Interface : vue Journal (filtres, détail, pagination, export CSV/JSONL)
- [ ] Interface : statistiques par modèle sur le tableau de bord (`/api/stats/`, 24 h / 30 jours)
- [ ] Interface : vue mission — budget modifiable, bouton « Relancer » par sous-tâche et « Relancer les échecs », lien vers le journal de la mission
- [ ] Tests Vitest des nouvelles vues
- [ ] Vérification dans le navigateur (Docker), README, commit de fin de semaine 3

## Semaine 4 — Extensions
- [ ] ComfyUI (image, vidéo, musique) dans la file `gpu`, déchargement d'Ollama avant chaque job (`keep_alive: 0`)
- [ ] Bibliothèque d'agents (format `.claude/agents/*.md`), commande `import_agents`, vue Agents
- [ ] Exécution parallèle respectant `depends_on`, assemblage final par Claude (`role="assemble"`)
- [ ] `docker compose up` complet avec ComfyUI

## Problèmes connus
- Port 8080 occupé sur cette machine par `as_shoppy_frm_v2-nginx-1` : régler `WEB_PORT` dans `.env` (testé sur 8095).
- API sans authentification : acceptable en réseau local uniquement.
- Aucun appel réel à Claude ni à OpenRouter testé (pas de clés) ; tout est simulé dans les tests.
- `run` lance toutes les sous-tâches sans attendre leurs dépendances (prévu semaine 4) ; la ligne de commande respecte l'ordre.
- Le budget est vérifié avant chaque appel : un seul appel peut le dépasser légèrement.
- `qwen3.5:9b` produit beaucoup de jetons de réflexion (lent, mais gratuit).
- VRAM affichée : modèles Ollama seulement (ComfyUI en semaine 4).
- Admin Django sans styles en production (fichiers statiques non servis).
- Statut « rejetée » prévu (F5) mais pas encore réglable à la main.
- `CLAUDE.md` cite `docs/cahier-des-charges.md`, mais le fichier s'appelle `docs/Cahier des charges — Orchestrateur multi-agents Claude.md` (renommer l'un ou l'autre).
- La réécriture de `routing.yaml` par l'interface remplace les commentaires du fichier par un en-tête standard.
- Modèle retiré de `routing.yaml` : désactivé en base, jamais supprimé (historique du journal conservé).
