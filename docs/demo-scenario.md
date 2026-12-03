# Scénario de démonstration — Harness

_Durée : 25 minutes (parcours principal) + 4 segments facultatifs · Public : décideurs et équipes qui traitent des
documents clients · Version : v0.5.0-alpha.1_

**Message à faire passer.** Un orchestrateur planifie le travail avec Claude, l'exécute au moindre coût (outils sans
IA, puis modèles locaux, puis cloud), fait relire chaque résultat par Claude, et garde les données clients sur la
machine. Tout est tracé, chiffré et contrôlable.

Toutes les données de la démo sont fictives (voir `demo/data/LISEZ-MOI.md`).

---

## 1. Avant la démo

### 1.1 Prérequis (une fois)

| Élément | Détail |
|---|---|
| Docker | Docker Engine et Compose v2 |
| Ollama sur l'hôte | Il doit écouter sur toutes les interfaces : `OLLAMA_HOST=0.0.0.0` |
| Modèles locaux | `ollama pull glm-ocr` · `ollama pull qwen3.5:9b` · `ollama pull minicpm-v4.5` |
| GPU | RTX 3060 12 Go. **Vérifiez avec `ollama ps` que le modèle tourne sur le GPU** (colonne PROCESSOR). Sur CPU, chaque étape prend plusieurs minutes et la démo ne tient plus dans le temps (voir § 4) |
| Clé Claude | `ANTHROPIC_API_KEY` : nécessaire pour planifier, relire et assembler. Coût d'une démo complète : environ 0,15 à 0,30 $ |

### 1.2 Lancer la pile (J-1, puis à nouveau 15 minutes avant)

```bash
./demo/run-demo.sh up
```

La commande génère les données fictives dans `demo/data/`, construit les images, démarre la pile (port 8095), crée
les comptes et précharge une mission. Elle propose de saisir la clé Claude (Entrée pour continuer sans clé), puis
affiche l'adresse et les identifiants (générés au hasard, stockés dans `demo/.env.demo`, hors dépôt).
`./demo/run-demo.sh info` les rappelle.

### 1.3 Check-list T-10 minutes

- [ ] `http://localhost:8095` s'ouvre ; connexion avec le compte administrateur.
- [ ] `./demo/run-demo.sh info` indique « Clé Claude : renseignée ».
- [ ] Le tableau de bord affiche la mission préchargée et la barre de VRAM.
- [ ] **Préchauffer les modèles** (le premier chargement coûte 10 à 60 s) :
      `for m in glm-ocr qwen3.5:9b minicpm-v4.5; do curl -s localhost:11434/api/generate -d "{\"model\":\"$m\",\"prompt\":\"ok\",\"stream\":false,\"keep_alive\":\"30m\"}" >/dev/null; done`
- [ ] `ollama ps` : les modèles sont chargés, PROCESSOR indique du GPU.
- [ ] Ouvrir `demo/data/` dans l'explorateur de fichiers (pour glisser les PDF dans le navigateur).
- [ ] Deuxième fenêtre de navigateur en navigation privée, prête pour le compte sans droits.

### 1.4 Les fichiers de démonstration

| Dossier | Contenu | Sert à |
|---|---|---|
| `factures/` | 8 factures : 5 PDF natifs, 3 scans (`-scan.pdf`, penchés et bruités) | Extraction, OCR |
| `contrats/` | 2 contrats de prestation, 2 pages | Résumé, points clés |
| `images/produits/` | 6 photos produit fictives (PNG) | Vision, fiches produit |
| `images/tickets/` | 2 tickets de caisse photographiés (JPEG) | OCR par modèle de vision |
| `notes/` | Compte rendu de réunion (Markdown) | Résumé, actions |
| `attendu/` | **Bonnes réponses** (JSON). Ne pas joindre aux missions | Vérifier les résultats |

Les fichiers sont reproductibles : `./demo/run-demo.sh data` régénère exactement les mêmes (graine fixe).

---

## 2. Déroulé

Les durées sont celles d'une démo sur GPU. Les encadrés « Dire » donnent l'idée à faire passer.

### Acte 1 — Connexion et vue d'ensemble (2 min)

1. Ouvrir `http://localhost:8095`, se connecter avec le compte administrateur.
2. **Montrer** le tableau de bord : missions actives, dépenses du jour, VRAM de la carte, statistiques par modèle.

> **Dire.** « Harness tourne sur votre machine. Les modèles locaux sont gratuits ; Claude n'intervient que là où il
> apporte de la valeur : planifier et relire. »

### Acte 2 — Le résultat final, tout de suite (3 min)

Ouvrir la mission **« [DÉMO préchargée] Pour chaque facture fournie… »**.

1. **Montrer** le kanban : trois sous-tâches validées (texte, OCR, champs).
2. **Montrer** le livrable final : tableau des 8 factures et total TTC.
3. **Montrer** les fichiers par zone : entrées, travail, livrables. Ouvrir `factures.json`, puis cliquer
   **Livrables (.zip)**.

> **Dire.** « Voici ce qu'on obtient. Je vous montre maintenant comment on y arrive, en direct. »
>
> **À préciser honnêtement.** Cette mission est préchargée avec les valeurs de référence : ce n'est pas la sortie d'un
> modèle, et le journal d'appels est vide pour elle. C'est le plan B si la démo en direct échoue.

### Acte 3 — Mission en direct : extraire les factures (8 min)

1. Retour au tableau de bord, formulaire **Nouvelle mission**.
2. **Client** : choisir « Verdier Équipements Pro (démo) » (ou *+ Nouveau client…* pour montrer la création).
3. **Domaine** : *Documents*. **Montrer** la mention « · données locales ».
4. **Modèle de mission** : *Extraire les champs d'une facture*. La demande se pré-remplit ; **montrer** l'indication
   « À joindre : Une ou plusieurs factures (PDF natif ou scanné) ».
5. **Fichiers joints** : sélectionner les 8 PDF de `demo/data/factures/`.
6. **Budget plafond** : 0,50 $. Cliquer **Demander un plan à Claude**.
7. **Montrer** le plan (10 à 20 s) : sous-tâches, agents, entrées et sorties, indicateur « sensible ». Modifier un
   point (par exemple le modèle d'une sous-tâche) pour montrer que le plan est éditable.
8. Cliquer **Valider et exécuter**.
9. **Montrer** le kanban en direct (temps réel) : les sous-tâches passent de « En attente » à « En cours » puis
   « À relire » et « Validée ». Commenter à chaque carte quel modèle travaille :
   - texte des PDF natifs : **outil `pdf_text`** (0 $, sans IA) ;
   - scans : **outil `pdf_ocr`** (Tesseract, dans le conteneur) ;
   - structuration en JSON : **modèle local** `qwen3.5:9b` ;
   - relecture de chaque résultat : **Claude**.
10. Quand la mission est terminée, **montrer** le livrable final et la zone « Livrables ».
11. **Vérifier** : ouvrir `demo/data/attendu/factures.json` et comparer 2 ou 3 factures (numéro, total TTC).

> **Dire.** « L'outil sans IA passe en premier : c'est gratuit et fiable. Le modèle local ne sert que pour comprendre et
> structurer. Claude relit : s'il n'est pas d'accord, il demande une correction, puis reprend la main si besoin. »

Repère mesuré : les 8 factures (natives et scans) sont lues sans erreur par les deux outils (7 champs sur 7 pour chacune).
Le reste du temps dépend du modèle local et de la relecture.

### Acte 4 — Confidentialité, coûts, traçabilité (4 min)

1. Menu **Domaines** → *Documents* : **montrer** « Données locales uniquement (jamais OpenRouter ; Claude relit) »,
   les règles par type de tâche et les modèles préférés dans l'ordre. Montrer aussi les 4 modèles de mission du domaine.
2. Menu **Journal** : filtrer sur la mission. **Montrer** une ligne par appel : rôle, modèle, panier, jetons, durée, coût,
   verdict de la relecture. Ouvrir un appel pour voir le prompt et la réponse. Montrer l'export CSV.
3. Revenir au tableau de bord : **statistiques par modèle** (nombre d'appels, coût, durée).

> **Dire.** « Chaque appel est journalisé, les clés d'API sont masquées, les dépenses viennent du journal et le budget
> bloque avant chaque appel payant. Rien de ce qui est confidentiel ne part vers un service cloud tiers. »

### Acte 5 — Deuxième cas d'usage : contrats (3 min)

1. Nouvelle mission, domaine *Documents*, modèle **Résumer un document**.
2. Joindre `contrats/contrat-1.pdf` et `contrat-2.pdf`. Compléter la demande : « Donne pour chaque contrat la date
   d'effet, la durée, le montant mensuel HT et le préavis. »
3. Valider le plan. **Comparer** le résultat avec `attendu/contrats.json`.

> **Dire.** « Même mécanique, autre métier : on a changé le modèle de mission, pas le moteur. »

### Acte 6 — Utilisateurs et droits (2 min)

1. Dans la fenêtre privée, se connecter avec le compte sans droits (`alice`).
2. **Montrer** : aucune mission visible (elle ne voit pas celles de l'administrateur) et pas de menus Paniers,
   Domaines, Agents ni Réglages.

> **Dire.** « Chaque mission appartient à son créateur. La configuration (paniers, domaines, réglages) ne peut être
> modifiée que par les administrateurs. »

### Acte 7 — Qualité mesurée (3 min)

Dans un terminal :

```bash
./demo/run-demo.sh bench
```

**Montrer** le score champ par champ, le coût, la durée et les modèles retenus, avec l'écart par rapport à l'exécution
précédente. Cette commande utilise le jeu de référence du dépôt (5 factures, 35 champs) et appelle Claude (environ
0,06 $).

> **Dire.** « Avant de changer un modèle, on rejoue ce jeu de référence : on sait si on gagne ou si on perd en qualité,
> en coût et en temps. Au dernier essai : 35 champs sur 35. »

### Clôture (1 min)

Récapituler : plan par Claude, exécution au moindre coût, relecture, données locales, journal et budget. Annoncer les
limites de la version alpha (§ 5).

---

## 3. Segments facultatifs

### A. Images : OCR de tickets de caisse (4 min)

Mission, domaine *Documents*, joindre `images/tickets/ticket-1.jpg` et `ticket-2.jpg` :
« Pour chaque ticket, donne le commerce, la date, le total TTC et la TVA. » Les tickets étant des images, le routeur
passe par un **modèle de vision local** (`glm-ocr`), un appel par ticket. Comparer avec `attendu/tickets.json`.

### B. Images : fiches produit (4 min)

Mission **sans domaine** (Général), joindre les 6 images de `images/produits/` :
« Pour chaque photo, écris un titre et une description de 30 mots pour une fiche e-commerce. » Si le plan n'envoie pas
la tâche à un modèle de vision, changez le modèle dans le plan (liste déroulante de la carte) pour `minicpm-v4.5`.
Comparer avec `attendu/produits.json` (produit, couleur, prix).

### C. Budget qui bloque (3 min)

Créer une mission avec un budget de **0,06 $**. Après le plan, la relecture est bloquée : la carte passe en
« bloquée par le budget ». Augmenter le budget dans la vue mission, puis **Relancer les échecs**.

> **Dire.** « Le budget n'est jamais dépassé de plus d'un appel : le contrôle se fait avant chaque appel payant. »

### D. Image, vidéo, musique (si ComfyUI tourne sur l'hôte)

Renseigner `COMFY_URL=http://host.docker.internal:8188` dans `demo/.env.demo`, puis `./demo/run-demo.sh up`.
Mission : « Génère une image de bouilloire en inox sur fond clair. » (consigne en anglais pour de meilleurs
résultats). Compter environ 35 s pour une image ; **ne pas** lancer la vidéo en démo (environ 16 min).

---

## 4. Plan B et dépannage

| Symptôme | Cause probable | Action |
|---|---|---|
| Le plan reste sur « Claude prépare le plan… » ou la mission échoue | Clé absente ou invalide | `./demo/run-demo.sh info` : la clé doit être « renseignée » ; sinon l'ajouter dans `demo/.env.demo` puis `./demo/run-demo.sh up` |
| Plan défectueux (fichiers manquants, noms bizarres) | Réponse de Claude imparfaite | **Redemander un plan** ; ou corriger les entrées et sorties dans la carte avant de valider |
| Étape locale très lente, puis « injoignable : ReadTimeout » | Ollama tourne sur le CPU, ou le modèle n'est pas chargé | `ollama ps` ; préchauffer les modèles ; sinon basculer sur la mission préchargée |
| « injoignable » immédiatement | Ollama n'écoute pas sur le réseau Docker | Démarrer Ollama avec `OLLAMA_HOST=0.0.0.0` |
| Une sous-tâche en échec | Modèle indisponible ou JSON invalide | **Relancer** la carte, ou **Relancer les échecs** |
| Connexion refusée (403 CSRF) | Adresse différente de `localhost` | Ajouter l'adresse à `DJANGO_CSRF_TRUSTED_ORIGINS` et `DJANGO_ALLOWED_HOSTS` dans `demo/.env.demo`, puis `up` |
| Port occupé | Un autre service utilise 8095 | Changer `WEB_PORT` et `DJANGO_CSRF_TRUSTED_ORIGINS` dans `demo/.env.demo`, puis `up` |
| Tout est cassé | — | Utiliser la mission préchargée (Acte 2) ; elle fonctionne sans modèle ni clé |

Commandes utiles : `./demo/run-demo.sh logs` · `down` (arrêt, données conservées) · `data` (régénérer les fichiers) ·
`reset` (efface tout, après confirmation).

**Si le GPU n'est pas utilisé** (pilote NVIDIA 550 sur la machine de développement, constaté le 2026-12-03) : les modèles
locaux tournent sur le CPU, le benchmark passe de 11 s à plus de 8 minutes et des délais de 600 s apparaissent. Dans ce
cas, ne faites pas les actes 3 et 5 en direct ; présentez l'acte 2 (mission préchargée) et expliquez la mécanique avec le
journal et la page Domaines. Voir `docs/rapport-tests-domaines.md`.

---

## 5. Limites à annoncer

Version **alpha** (`v0.5.0-alpha.1`). À dire franchement si la question est posée :

- Le domaine Documents est le seul abouti ; « Visuels produits » et « Code » arrivent ensuite.
- Le panier OpenRouter n'a pas encore été testé avec une clé réelle.
- Les résultats dépendent des modèles locaux : Claude relit, mais un cas difficile peut demander une correction ou une reprise.
- L'interface est prévue pour un réseau local ; pas de HTTPS dans cette pile (accès distant : VPN).
- Mesure de référence : benchmark factures à 100 % (35 champs), voir `docs/rapport-tests-domaines.md`.
- Les actes 3 et 5 (missions en direct) n'ont pas été rejoués de bout en bout dans cette pile Docker : la préparation a
  vérifié le démarrage, la connexion, la mission préchargée, l'isolation des comptes et la lecture des factures par
  les outils. Faites une répétition complète avant une démonstration publique.

## 6. Questions fréquentes

| Question | Réponse courte |
|---|---|
| Où partent mes documents ? | Nulle part : outils et modèles locaux sur votre machine. Claude reçoit les extraits à relire (domaine « données locales » : jamais OpenRouter). |
| Combien ça coûte ? | Outils et modèles locaux : 0 $. Claude : environ 0,06 $ pour une exécution du benchmark, 0,05 $ pour un plan. Budget plafonné par mission. |
| Et si Claude n'est pas disponible ? | Les outils et modèles locaux continuent ; sans relecture, la mission ne peut pas être validée. |
| Peut-on changer de modèle ? | Oui : page Paniers, ou fichier `routing.yaml`. Le benchmark mesure l'effet du changement. |
| Pourquoi parfois lent ? | Les modèles locaux se chargent en mémoire GPU au premier appel ; un seul modèle à la fois sur 12 Go. |

## 7. Après la démo

```bash
./demo/run-demo.sh down     # arrêter (garder les données)
./demo/run-demo.sh reset    # tout supprimer : base, fichiers de mission, configuration, demo/data
```

Les identifiants de la démo ne sont valables que pour cette pile et sont stockés dans `demo/.env.demo` (hors dépôt).
