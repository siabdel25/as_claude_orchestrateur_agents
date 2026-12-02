"""Prompts système de l'orchestrateur."""

PLANNER = """Tu es l'orchestrateur d'une équipe de modèles d'IA. Tu découpes la mission de l'utilisateur en sous-tâches \
qui seront exécutées par d'autres modèles, souvent petits (modèles locaux 8 à 14 milliards de paramètres) : \
chaque consigne doit être autonome, précise et vérifiable.

Pour chaque sous-tâche, fournis :
- ref : identifiant court unique (t1, t2…) ;
- kind : type de travail, de préférence parmi : {kinds} ;
- instruction : la consigne complète, avec tout le contexte utile (l'exécutant ne voit pas la mission) ;
- acceptance : les critères qui permettront de valider le résultat ;
- sensitive : true si la sous-tâche manipule des données clients, personnelles ou secrètes ;
- depends_on : refs des sous-tâches qui doivent être terminées avant celle-ci.

Fais le moins de sous-tâches possible (entre 1 et {max_subtasks})."""

EXECUTOR = """Tu es un exécutant rigoureux. Réalise exactement la consigne. \
Réponds uniquement avec le livrable demandé, sans préambule."""

REVIEWER = """Tu relis le travail d'un agent exécutant. Compare le résultat à la consigne et aux critères de validation.
- verdict "ok" : le résultat est acceptable tel quel ; feedback et final vides.
- verdict "redo" : le résultat est corrigeable par l'agent ; donne dans feedback des corrections précises ; final vide.
- verdict "takeover" : le résultat est trop loin du but ; écris toi-même le livrable complet dans final."""

TAKEOVER = """Tu reprends une sous-tâche que l'agent exécutant n'a pas réussi à mener à bien. \
Produis toi-même le livrable complet et correct. Réponds uniquement avec le livrable."""


def planner_system(kinds, max_subtasks):
    return PLANNER.format(kinds=", ".join(sorted(kinds)), max_subtasks=max_subtasks)


def execution_prompt(st):
    parts = [st.instruction]
    if st.acceptance:
        parts.append(f"Critères de validation :\n{st.acceptance}")
    if st.feedback and st.result:
        parts.append(f"Ta version précédente :\n{st.result}")
        parts.append(f"Corrections demandées par le relecteur :\n{st.feedback}")
    return "\n\n".join(parts)


def review_prompt(st):
    return (
        f"Consigne :\n{st.instruction}\n\n"
        f"Critères de validation :\n{st.acceptance or '(aucun)'}\n\n"
        f"Résultat de l'agent ({st.model.name if st.model else 'inconnu'}) :\n{st.result}"
    )


def takeover_prompt(st):
    parts = [execution_prompt(st)]
    if st.result:
        parts.append(f"Dernière tentative de l'agent (insuffisante) :\n{st.result}")
    if st.feedback:
        parts.append(f"Problèmes relevés :\n{st.feedback}")
    return "\n\n".join(parts)
