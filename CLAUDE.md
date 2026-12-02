# CLAUDE.md — Projet harness

## Au démarrage de chaque session
1. Lis docs/HANDOFF.md (où on en est, prochaine étape).
2. Lis docs/TODO.md (avancement par semaine).
3. Référence fonctionnelle : docs/cahier-des-charges.md.

## Stack
- Backend : Python, Django, DRF, Celery, Redis, Django Channels (dossier backend/).
- Base : SQLite en dev et tests, PostgreSQL en prod.
- Frontend : Vue 3, Axios, Bootstrap (dossier frontend/).
- Docker Compose. Ollama tourne sur l'hôte Debian (host.docker.internal:11434).

## Règles
- Clés API uniquement dans .env, jamais versionné.
- Sous-tâche "sensitive" : jamais vers le cloud.
- File Celery "gpu" en concurrence 1 ; Ollama et ComfyUI jamais en même temps sur la carte.
- Tests pytest avec mocks des appels Claude, Ollama, OpenRouter ; ils doivent passer avant chaque commit.
- Un commit par étape terminée.

## En fin de session ou d'étape
- Mets à jour docs/TODO.md.
- Réécris docs/HANDOFF.md : fait, décisions et raisons, problèmes ouverts, prochaine étape précise.
