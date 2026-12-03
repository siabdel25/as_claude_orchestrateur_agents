# Rapport de tests par domaine — Harness

_Date : 2026-12-03 · Version testée : commit `d481b25` · Rédigé après l'essai réel avec une clé Anthropic._

Ce rapport décrit ce qui a été testé, avec quels paniers (modèles) et outils, pour quel résultat et à quel coût.
Il sépare strictement :

- **Mesuré aujourd'hui** (2026-12-03) : essais réels avec Claude, Ollama local et une base jetable ;
- **Mesuré avant** (2026-12-02, repris de `docs/HANDOFF.md` et `docs/TODO.md`) : non refait aujourd'hui ;
- **Automatisé** : tests pytest et Vitest, avec Claude, Ollama et OpenRouter simulés ;
- **Non testé** : indiqué explicitement.

## 1. Résumé

| Domaine | Cas d'usage testés en réel | Résultat | Coût Claude |
|---|---|---|---|
| **Documents** | Benchmark factures (5 PDF dont 2 scannés), 2 exécutions | 80 % puis **100 %** (35 champs) | 0,127 $ puis 0,063 $ |
| **Documents** | Planification par Claude depuis un modèle de mission, 2 exécutions | Plan correct après correction de la consigne | 0,058 $ puis 0,054 $ |
| **Visuels / médias** (hors domaine, ComfyUI) | Image, vidéo, musique | OK le 2026-12-02 (non refait) | 0 $ |
| **Code** | Aucun | Non testé, domaine non créé (P3) | — |

Coût réel total des essais du jour : **≈ 0,30 $** (budget d'essai fixé à 0,50 $ par mission).

Trois défauts réels ont été trouvés et corrigés (section 7). Un problème majeur reste ouvert : **Ollama tourne
sur le CPU** (section 8), ce qui a fait passer le benchmark de 11 s à 25 min.

## 2. Environnement de test

| Élément | Valeur |
|---|---|
| Machine | Debian 13 (trixie), RTX 3060 12 Go |
| Pilote NVIDIA | 550.163.01 (mise à jour vers ≥ 570 préparée, non faite) |
| Ollama | 0.40.4, sur l'hôte, `localhost:11434` |
| Base | SQLite jetable (pas `db.sqlite3`), migrations 0001 à 0010 |
| Claude | Clé API réelle dans `.env`, modèle `claude-opus-5-5` (relecteur, planificateur, assembleur) |
| OpenRouter | Pas de clé : **jamais testé en réel** |
| Tesseract / OCRmyPDF | Absents de l'hôte (présents dans l'image Docker) |
| Lancement | `manage.py` sur l'hôte (pas Docker), `OLLAMA_URL` et `COMFY_URL` exportés vers `localhost` |
| Utilisateur | Administrateur de test, créé dans la base jetable |

Conséquence : l'outil `pdf_ocr` a échoué proprement (Tesseract absent) et le routeur est passé au modèle de
vision `glm-ocr`. C'est le chemin de repli du domaine Documents, testé ici de façon réelle.

## 3. Paniers et modèles utilisés

Source : `backend/config/routing.yaml` (15 modèles). Coûts en $ par million de jetons (entrée / sortie).

| Panier | Modèle | Rôle dans les tests | Coût | Utilisé aujourd'hui |
|---|---|---|---|---|
| `tool` | `tool:pdf_text` | Texte des PDF natifs (pdfplumber) | 0 | Oui, 3 appels par exécution |
| `tool` | `tool:pdf_ocr` | OCR des scans (OCRmyPDF + Tesseract) | 0 | Tenté : indisponible (Tesseract absent) |
| `local` | `glm-ocr:latest` (vision, 16k) | Lecture des scans | 0 | Oui |
| `local` | `qwen3.5:9b` (64k) | Extraction JSON | 0 | Oui |
| `local` | `minicpm-v4.5:latest` (vision) | Vision, 2e choix du domaine | 0 | Non |
| `local` | `qwen2.5-coder:14b` (16k) | Code, extraction | 0 | Non aujourd'hui (mesuré le 2026-12-02) |
| `local` | `comfy:z-image-turbo`, `comfy:wan22-video`, `comfy:ace-step-music` | Image, vidéo, musique | 0 | Non aujourd'hui (mesuré le 2026-12-02) |
| `cloud` | `deepseek/deepseek-v4.1-flash` (0,051 / 0,567) | OpenRouter | variable | **Non testé** |
| `cloud` | `z-ai/glm-5.3` (0,07 / 1,4) | OpenRouter | variable | **Non testé** |
| `cloud` | `moonshotai/kimi-k3.1-pro` (0,253 / 8,8) | OpenRouter | variable | **Non testé** |
| `cloud` | `google/gemini-3.8-flash` (0,825 / 4,125) | OpenRouter | variable | **Non testé** |
| `claude` | `claude-opus-5-5` (4 / 20) | Plan, relecture, reprise, assemblage, notation | 0,30 $ au total | Oui |
| `claude` | `claude-sonnet-5-5` (2 / 10), désactivé | Réserve | — | Non |

Ordre de repli du routeur : **outil → local → cloud → Claude**. Le domaine Documents est « données locales
uniquement » : jamais OpenRouter, Claude relit.

## 4. Outils sans IA

| Outil | Bibliothèque (licence) | Entrée / sortie | Résultat aujourd'hui |
|---|---|---|---|
| `pdf_text` | pdfplumber (MIT) | PDF natif → texte par page | OK sur les 3 factures natives ; refuse proprement les scans (« Aucun texte extractible… OCR nécessaire ») |
| `pdf_ocr` | OCRmyPDF (MPL-2.0) + Tesseract fra/eng | PDF scanné → PDF avec texte | Échec propre : « OCR indisponible : Tesseract n'est pas installé » |

PyMuPDF a été écarté (licence AGPL). Les outils ne sont pas relus par Claude (étapes mécaniques) et tournent
dans la file `celery` (CPU).

## 5. Agents du domaine Documents

| Agent | Types | Modèle par défaut | Rôle |
|---|---|---|---|
| `ocr-reader` | `ocr` | `glm-ocr:latest` | Lit les scans |
| `extractor` | `extraction` | `qwen3.5:9b` | Structure en JSON |
| `summarizer` | `summary` | local | Résume |

## 6. Domaine Documents — cas d'usage

### 6.1 Benchmark `documents/factures`

Jeu de référence : 5 factures PDF (3 natives, 2 scannées, FA-2026-104 et FA-2026-105), 7 champs par facture
(numéro, date, client, total HT, TVA, total TTC, échéance), soit **35 champs attendus**. Plan fixe en 3 sous-tâches :
`texte` (outil `pdf_text`) → `ocr` (agent `ocr-reader`) → `champs` (agent `extractor`), puis assemblage par Claude.
Commande : `manage.py run_benchmark documents`.

#### Exécution 1 — 80 % (28 / 35), 513 s, 0,1268 $

| # | Rôle | Modèle | Verdict | Durée | Jetons e/s | Coût |
|---|---|---|---|---|---|---|
| 1 | exec | `tool:pdf_text` | — | 0 s | — | 0 |
| 2 | exec | `tool:pdf_text` (scans) | refus : pas de texte | 0 s | — | 0 |
| 3 | exec | `tool:pdf_ocr` | refus : Tesseract absent | 0 s | — | 0 |
| 4 | exec | `glm-ocr:latest` (2 scans en une fois) | — | 126,5 s | 5196 / 152 | 0 |
| 5 | review | `claude-opus-5-5` | ok | 3,2 s | 644 / 108 | 0,0047 $ |
| 6 | exec | `qwen3.5:9b` | — | 132,8 s | 1362 / 465 | 0 |
| 7 | review | `claude-opus-5-5` | **redo** | 6,1 s | 1030 / 510 | 0,0143 $ |
| 8 | exec | `qwen3.5:9b` | — | 113,3 s | 1698 / 541 | 0 |
| 9 | review | `claude-opus-5-5` | **redo** | 8,1 s | 1229 / 803 | 0,0210 $ |
| 10 | exec | `qwen3.5:9b` | — | 91,0 s | 1939 / 418 | 0 |
| 11 | review | `claude-opus-5-5` | **redo** | 11,3 s | 1077 / 819 | 0,0207 $ |
| 12 | takeover | `claude-opus-5-5` | — | 12,3 s | 2737 / 1391 | 0,0388 $ |
| 13 | assemble | `claude-opus-5-5` | — | 8,4 s | 2217 / 920 | 0,0273 $ |

**Diagnostic.** `glm-ocr` a reçu 2 scans et n'a lu que FA-2026-104. La relecture de l'étape OCR a validé (aucun
critère d'acceptation sur cette étape). Ensuite, `qwen3.5:9b` n'a produit que 4 factures sur 5, Claude a demandé
3 corrections (« la liste contient 4 objets au lieu de 5 ») puis a repris la tâche, mais sans texte de FA-2026-105
dans ses entrées. Les 7 erreurs sont toutes sur FA-2026-105 (« enregistrement absent »).
Modèles retenus : texte = `tool:pdf_text`, ocr = `glm-ocr`, champs = `claude-opus-5-5`.

#### Exécution 2 (après correction) — 100 % (35 / 35), 1506 s, 0,0627 $

| # | Rôle | Modèle | Verdict | Durée | Jetons e/s | Coût |
|---|---|---|---|---|---|---|
| 14 | exec | `tool:pdf_text` | — | 0 s | — | 0 |
| 15 | exec | `tool:pdf_text` (scans) | refus | 0 s | — | 0 |
| 16 | exec | `tool:pdf_ocr` | refus : Tesseract absent | 0 s | — | 0 |
| 17 | exec | `glm-ocr:latest` (scan FA-104) | — | 63,9 s | 2657 / 152 | 0 |
| 18 | exec | `glm-ocr:latest` (scan FA-105) | — | 54,0 s | 2657 / 127 | 0 |
| 19 | review | `claude-opus-5-5` | ok | 2,3 s | 808 / 96 | 0,0052 $ |
| 20 | exec | `qwen3.5:9b` | **ReadTimeout** | 600,1 s | — | 0 |
| 21 | exec | `glm-ocr:latest` (repli) | — | 14,6 s | 1588 / 119 | 0 |
| 22 | review | `claude-opus-5-5` | **redo** | 9,6 s | 727 / 698 | 0,0169 $ |
| 23 | exec | `glm-ocr:latest` | — | 5,3 s | 2099 / 52 | 0 |
| 24 | review | `claude-opus-5-5` | **redo** | 7,8 s | 656 / 555 | 0,0137 $ |
| 25 | exec | `glm-ocr:latest` | **ReadTimeout** | 600,1 s | — | 0 |
| 26 | exec | `qwen3.5:9b` | — | 139,4 s | 1856 / 423 | 0 |
| 27 | review | `claude-opus-5-5` | ok | 3,0 s | 1041 / 164 | 0,0074 $ |
| 28 | assemble | `claude-opus-5-5` | — | 5,9 s | 1301 / 716 | 0,0195 $ |

**Diagnostic.** Les deux scans sont maintenant lus (appels 17 et 18). Les 35 champs sont exacts. Les 1506 s
viennent de **deux délais de 600 s** : Ollama travaillait sur le CPU (section 8). Sans ces délais, l'exécution
tient en environ 5 minutes. Modèles retenus : texte = `tool:pdf_text`, ocr = `glm-ocr`, champs = `qwen3.5:9b`.

#### Comparaison

| | Exécution 1 | Exécution 2 |
|---|---|---|
| Score | 80 % (28/35) | **100 %** (35/35) |
| Corrections demandées par Claude | 2 | 2 |
| Modèle des champs | `claude-opus-5-5` (reprise) | `qwen3.5:9b` (local) |
| Appels Claude | 6 | 5 |
| Coût | 0,1268 $ | 0,0627 $ |
| Durée | 513 s | 1506 s (2 × 600 s de délai) |

### 6.2 Planification par Claude (modèle « Extraire les champs d'une facture »)

Cas : mission Documents créée depuis le premier modèle de mission, avec les 5 factures en entrée, sans exécution.

| Essai | Plan obtenu | Problème | Coût |
|---|---|---|---|
| Mission 3 (avant correction) | 4 sous-tâches : `pdf_text`, `ocr`, `extraction`, `review` ; entrées `input/*.pdf`, sorties `<nom_pdf>.txt`, `<nom_pdf>.json` | `input/*.pdf` jamais résolu (aucun fichier lu) ; `<nom_pdf>.txt` serait devenu un nom littéral | 0,0579 $ |
| Mission 4 (après correction) | 3 sous-tâches : `ocr` → `extraction` → `review` ; entrées `input/*.pdf`, sorties `textes_factures.txt`, `factures.json`, `factures_validees.json`, `rapport_relecture.md` | Aucun : noms réels, dépendances cohérentes | 0,0538 $ |

### 6.3 Modèles de mission du domaine

| Modèle de mission | Test réel | Test automatisé |
|---|---|---|
| Extraire les champs d'une facture | **Oui** (planification, section 6.2) | Import YAML, API, interface |
| Résumer un document | Non | Import YAML, API, interface |
| Rendre un PDF scanné interrogeable (OCR) | Non | Import YAML, API, interface |
| Extraire le texte d'un PDF | Non | Import YAML, API, interface |

### 6.4 Mesures antérieures (2026-12-02, GPU actif, non refaites)

| Cas | Modèles / outils | Résultat |
|---|---|---|
| 2 factures (1 native, 1 scannée), mission réelle sous Docker | `pdf_text` + `pdf_ocr` + `glm-ocr` + `qwen3.5:9b`, sans Claude | JSON exact |
| Benchmark factures, `--no-review` | `qwen3.5:9b` | 100 % en 11 s |
| Benchmark factures, `--no-review` | `qwen2.5-coder:14b` | 100 % en 48 s |

Comparaison utile : avec le GPU, le benchmark prend 11 s ; sur CPU, entre 513 s et 1506 s.

## 7. Défauts trouvés pendant les essais

| # | Défaut | Cause | Correction | Test de non-régression |
|---|---|---|---|---|
| 1 | Score de 80 % : la facture FA-2026-105 disparaît | `glm-ocr` ne lit qu'un document quand on lui en donne plusieurs | Un appel par document pour un modèle de vision local (`services._file_groups`) | `test_vision_model_reads_one_scanned_document_per_call` |
| 2 | Le plan de Claude ne lit aucun fichier | `input/*.pdf` : jokers jamais résolus | Jokers acceptés dans les entrées (`missionfiles.subtask_files`) | `test_plan_wildcards_and_placeholders` |
| 3 | Fichiers de sortie nommés `<nom_pdf>.txt` | Noms à trous dans le plan | Noms contenant `<>*?{}` écartés ; consigne du planificateur précisée | idem |

Observation non corrigée : la relecture a validé l'étape OCR alors qu'un seul des deux scans avait été lu, car
l'étape n'avait aucun critère d'acceptation. Les modèles de mission pourraient imposer un critère par défaut.

## 8. Problèmes ouverts

1. **Ollama tourne à 100 % sur le CPU.** `ollama ps` indique « 100 % CPU », même pour `ministral-3:3b`, avec 0,7 Go de
   VRAM utilisés. Cause probable : pilote NVIDIA 550 trop ancien pour les runners CUDA d'Ollama 0.40.4 (non vérifié,
   les journaux demandent sudo). Effet : durées multipliées par 50 à 130 et délais de 600 s. Action : mettre à jour le pilote
   (script prêt), puis relancer le benchmark (11 s attendues).
2. **Publication dans `output/` non vérifiée en réel** : une mission complète lancée depuis l'interface (plan de
   Claude, exécution, relecture, livrables) n'a pas été jouée de bout en bout à cause de la lenteur CPU.
3. **OpenRouter jamais testé** (pas de clé) : les 4 modèles du panier `cloud` ne sont couverts que par des tests simulés.
4. **Tesseract absent de l'hôte** : `pdf_ocr` n'a été testé en réel que sous Docker (2026-12-02).
5. **Un seul cas de référence** (factures) : aucun cas pour résumé, OCR seul ni texte brut.

## 9. Domaine Visuels produits / médias (ComfyUI) et Code

| Cas d'usage | Modèle | Résultat (2026-12-02, non refait) |
|---|---|---|
| Image | `comfy:z-image-turbo` (agent `image-maker`) | ≈ 35 s par image ; bascule GPU Ollama ↔ ComfyUI vérifiée |
| Vidéo | `comfy:wan22-video` (agent `video-maker`) | MP4 1280×704, 5 s, ≈ 16 min ; deux chats au lieu d'un avec une consigne en français |
| Musique | `comfy:ace-step-music` (agent `music-maker`) | MP3 30 s en ≈ 6 s ; qualité réduite (codes audio désactivés, pilote 550) |
| Mission image puis texte sous Docker | ComfyUI puis `qwen3.5:9b`, file `gpu` | Image affichée dans la vue mission |

Le domaine « Visuels produits » n'existe pas encore (P3) : ces cas ont été joués hors domaine. Le domaine « Code »
n'a pas été testé (agents `coder`, `code-reviewer`, `test-writer` créés, aucune mission).

## 10. Tests automatisés

Tous avec Claude, Ollama et OpenRouter simulés. État au commit `d481b25` : **234 pytest** et **32 Vitest** passent,
`ruff` propre, build Vite correct.

| Fichier pytest | Tests | Sujet |
|---|---|---|
| `test_api.py` | 13 | API missions, sous-tâches |
| `test_auth.py` | 10 | Connexion, propriétaires, WebSocket |
| `test_benchmark.py` | 8 | Missions de référence, notation |
| `test_commands.py` | 6 | `run_mission`, `seed_models` |
| `test_connectors.py` | 18 | Claude, Ollama, OpenRouter, ComfyUI |
| `test_dashboard.py` | 3 | Tableau de bord |
| `test_planning.py` | 7 | Plan JSON, cycles |
| `test_realtime.py` | 7 | WebSocket |
| `test_router.py` | 12 | Routage, repli, « sensitive » |
| `test_services.py` | 19 | Exécution, relecture, reprise |
| `test_week3.py` | 33 | Journal, coûts, budget, routing.yaml |
| `test_week4.py` | 34 | Agents, dépendances, ComfyUI |
| `test_week5.py` | 30 | Domaines, fichiers, outils, modèles de mission |

| Fichier Vitest | Tests |
|---|---|
| `auth.test.js` | 4 |
| `format.test.js` | 2 |
| `SubTaskCard.test.js` | 4 |
| `week3.test.js` | 10 |
| `week4.test.js` | 4 |
| `week5.test.js` | 4 |
| `ws.test.js` | 4 |

(Le total pytest dépasse la somme des fonctions car certains tests sont paramétrés.)

## 11. Coûts

| Poste | Appels Claude | Jetons e/s | Coût |
|---|---|---|---|
| Benchmark, exécution 1 | 6 | 19 129 / 6 127 (tous appels) | 0,1268 $ |
| Benchmark, exécution 2 | 5 | 15 390 / 3 102 | 0,0627 $ |
| Plan, mission 3 | 1 | 1 699 / 2 557 | 0,0579 $ |
| Plan, mission 4 | 1 | 1 814 / 2 328 | 0,0538 $ |
| Appel de validation de la clé | 1 | 19 / 4 | < 0,001 $ |
| **Total** | | | **≈ 0,30 $** |

Les appels locaux et les outils coûtent 0 $.

## 12. Recommandations

1. Mettre à jour le pilote NVIDIA, vérifier `ollama ps` (GPU attendu), puis refaire le benchmark : cible 11 s.
2. Rejouer une mission complète depuis l'interface pour vérifier la publication dans `output/`.
3. Ajouter des critères d'acceptation par défaut dans les modèles de mission (par exemple « un résultat par fichier d'entrée »).
4. Ajouter des cas de référence : résumé, OCR seul, factures avec pièges (montants à virgule, TVA multiples).
5. Obtenir une clé OpenRouter pour tester le panier `cloud` (domaines non confidentiels seulement).
6. Installer Tesseract sur l'hôte, ou tester toujours sous Docker, pour couvrir `pdf_ocr` en réel.
