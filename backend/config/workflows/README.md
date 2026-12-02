# Workflows ComfyUI

Un modèle `comfy:<nom>` du panier local exécute le workflow `<nom>.json` de ce dossier.

1. Concevez le workflow dans l'interface ComfyUI (http://localhost:8188 avec le profil `comfy`).
2. Menu « Workflow » → « Export (API) » : enregistrez le fichier ici sous `<nom>.json`.
3. Dans le texte du prompt positif, remplacez la consigne par `{{prompt}}` ; pour une graine aléatoire,
   remplacez la valeur de `seed` (ou `noise_seed`) par la chaîne `"{{seed}}"`.
4. Dans Paniers → Local, ajoutez le modèle `comfy:<nom>` (ou dans `config/routing.yaml`), puis activez-le.

Les types de sous-tâches `image`, `video`, `audio` et `music` (réglage `MEDIA_KINDS`) ne sont confiés qu'à ces
workflows ; les fichiers produits arrivent dans `artifacts/<client>/<mission>/work/`.
Avant chaque job ComfyUI, les modèles Ollama sont déchargés de la carte, et inversement.
