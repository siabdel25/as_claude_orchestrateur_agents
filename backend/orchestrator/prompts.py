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
- depends_on : refs des sous-tâches dont le résultat est nécessaire ; leurs résultats seront transmis à celle-ci.
  Les sous-tâches sans dépendance entre elles s'exécutent en parallèle ;
- inputs : fichiers que la sous-tâche doit lire (input/<nom> pour les fichiers fournis, work/<ref>/<nom> pour ceux
  produits par une autre sous-tâche, à mettre aussi dans depends_on) ; liste vide sinon ;
  Un joker est permis pour lire plusieurs fichiers d'un coup (ex. "input/*.pdf") ;
- outputs : noms exacts des fichiers que la sous-tâche doit produire (ex. ["facture1.json"]) ; jamais de joker ni de
  nom à trous du type <nom> : pour N documents, soit un fichier de sortie par document nommé en toutes lettres, soit un
  seul fichier récapitulatif ; liste vide sinon.

Pour les étapes mécaniques (extraire le texte d'un PDF, OCR…), choisis un type couvert par un outil : il est plus
rapide, gratuit et fiable ; garde les modèles pour comprendre, structurer et rédiger.

Fais le moins de sous-tâches possible (entre 1 et {max_subtasks}).{tools}{agents}{files}"""

EXECUTOR = """Tu es un exécutant rigoureux. Réalise exactement la consigne. \
Réponds uniquement avec le livrable demandé, sans préambule."""

REVIEWER = """Tu relis le travail d'un agent exécutant. Compare le résultat à la consigne et aux critères de validation.
- verdict "ok" : le résultat est acceptable tel quel ; feedback et final vides.
- verdict "redo" : le résultat est corrigeable par l'agent ; donne dans feedback des corrections précises ; final vide.
- verdict "takeover" : le résultat est trop loin du but ; écris toi-même le livrable complet dans final."""

ASSEMBLER = """Tu es l'orchestrateur. Toutes les sous-tâches de la mission sont terminées et validées.
Assemble le livrable final demandé par la mission à partir de leurs résultats : cohérent, complet, sans doublon.
Ne mentionne pas l'organisation interne (sous-tâches, agents, modèles). Réponds uniquement avec le livrable."""

TAKEOVER = """Tu reprends une sous-tâche que l'agent exécutant n'a pas réussi à mener à bien. \
Produis toi-même le livrable complet et correct. Réponds uniquement avec le livrable."""


def planner_system(kinds, max_subtasks, agents_catalog="", tools_catalog="", files_block="", domain=None):
    agents = (
        "\n\nAgents spécialisés disponibles (choisis de préférence leurs types) :\n" + agents_catalog
        if agents_catalog
        else ""
    )
    tools = "\n\nOutils disponibles (sans IA, essayés en premier) :\n" + tools_catalog if tools_catalog else ""
    files = "\n\n" + files_block if files_block else ""
    text = PLANNER.format(kinds=", ".join(sorted(kinds)), max_subtasks=max_subtasks, agents=agents, tools=tools,
                          files=files)
    if domain is not None:
        text += f"\n\nDomaine de la mission : {domain.name}. {domain.description}".rstrip()
        if not domain.cloud_allowed:
            text += "\nDonnées confidentielles : elles restent sur la machine (aucun envoi au cloud)."
    return text


def _clip(text, limit):
    return text if len(text) <= limit else text[:limit] + f"\n[… {len(text) - limit} caractères coupés]"


def dependencies_block(dependencies, limit):
    """dependencies : sous-tâches terminées dont celle-ci dépend."""
    if not dependencies:
        return ""
    parts = [f"### {d.ref} ({d.kind})\n{_clip(d.result, limit)}" for d in dependencies]
    return "Résultats des étapes précédentes, à utiliser :\n\n" + "\n\n".join(parts)


def execution_prompt(st, dependencies=(), dep_limit=6000, files_block="", output_note=""):
    parts = [st.instruction]
    deps = dependencies_block(dependencies, dep_limit)
    if deps:
        parts.append(deps)
    if files_block:
        parts.append(files_block)
    if output_note:
        parts.append(output_note)
    if st.acceptance:
        parts.append(f"Critères de validation :\n{st.acceptance}")
    if st.feedback and st.result:
        parts.append(f"Ta version précédente :\n{st.result}")
        parts.append(f"Corrections demandées par le relecteur :\n{st.feedback}")
    return "\n\n".join(parts)


def review_prompt(st, produced=""):
    text = (
        f"Consigne :\n{st.instruction}\n\n"
        f"Critères de validation :\n{st.acceptance or '(aucun)'}\n\n"
        f"Résultat de l'agent ({st.model.name if st.model else 'inconnu'}) :\n{st.result}"
    )
    if produced:
        text += f"\n\nFichiers produits par l'agent :\n{produced}"
    return text


def assemble_prompt(mission, subtasks, limit=12000):
    parts = [f"Mission :\n{mission.prompt}", "Résultats validés des sous-tâches :"]
    parts += [f"### {st.ref} ({st.kind}) — {st.instruction[:200]}\n{_clip(st.result, limit)}" for st in subtasks]
    return "\n\n".join(parts)


def takeover_prompt(st, dependencies=(), dep_limit=6000):
    parts = [execution_prompt(st, dependencies, dep_limit)]
    if st.result:
        parts.append(f"Dernière tentative de l'agent (insuffisante) :\n{st.result}")
    if st.feedback:
        parts.append(f"Problèmes relevés :\n{st.feedback}")
    return "\n\n".join(parts)
