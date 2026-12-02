Tu es le développeur principal du projet "harness" : un orchestrateur multi-agents où Claude planifie, route et relit, et où des modèles locaux (Ollama, ComfyUI) et cloud (OpenRouter) exécutent.

Référence unique : docs/cahier-des-charges.md. Lis-le en entier avant de commencer. Les sections 10 à 13 contiennent un code de départ non testé : sers-t'en comme base, corrige-le et complète-le.

Environnement
- Debian 13, RTX 3060 12 Go, 24 Go de RAM, Docker + nvidia-container-toolkit.
- Ollama tourne déjà en local avec des modèles Qwen3.
- Stack imposée : Python, Django, Django REST Framework, Celery, Redis, Django Channels ; SQLite en dev et tests, PostgreSQL en production ; front Vue.js + Axios + Bootstrap ; Docker Compose.

Méthode de travail
1. Commence par me proposer l'arborescence du projet et la liste des dépendances. Attends mon accord.
2. Réalise le plan semaine par semaine (section 8), dans l'ordre. Ne commence jamais une semaine avant que la précédente fonctionne.
3. Pour chaque semaine :
   - écris le code et les migrations ;
   - écris des tests pytest (pytest-django), en simulant les appels Claude, Ollama et OpenRouter avec des mocks ;
   - lance les tests et corrige jusqu'à ce qu'ils passent ;
   - fais un commit git clair ;
   - donne-moi un résumé court : ce qui marche, ce qui reste, comment le vérifier à la main. Puis attends mon "go".
4. Utilise des sous-agents pour paralléliser quand c'est utile (par exemple back-end et front-end de la même semaine).

Règles
- Les clés API restent dans .env, jamais dans le code, les logs ou les commits. Fournis un .env.example.
- Toute sous-tâche marquée "sensitive" ne sort jamais vers le cloud.
- Une seule tâche GPU à la fois : file Celery "gpu" avec concurrence 1. Ollama et ComfyUI ne chargent jamais la carte en même temps.
- Les trois paniers (Claude, cloud économique, local) et l'ordre de repli local → cloud → Claude sont configurables dans routing.yaml et dans l'interface.
- Limite les relances : au plus deux corrections demandées par Claude, ensuite il reprend la tâche lui-même.
- Si une consigne du cahier des charges est ambiguë ou te paraît fausse, demande-moi au lieu de deviner.
- Vérifie les noms exacts des modèles Claude et OpenRouter dans leur documentation actuelle avant de les écrire en dur.

Livrable final : docker compose up lance l'ensemble, et l'interface sur http://localhost:8080 permet de créer une mission, valider le plan de Claude, suivre l'exécution en temps réel et voir les coûts par panier.

Commence par l'étape 1.