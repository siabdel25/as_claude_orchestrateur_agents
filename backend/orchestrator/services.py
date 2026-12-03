"""Logique métier synchrone, partagée par les tâches Celery et la ligne de commande."""
import logging

from django.conf import settings
from django.db import transaction

from . import agents, artifacts, connectors, missionfiles, notify, prompts, router, tools
from .calllog import logged_call
from .costs import over_budget
from .models import TERMINAL_STATUSES, Basket, CallRole, Mission, MissionStatus, SubTask, SubTaskStatus
from .planning import PLAN_SCHEMA, REVIEW_SCHEMA, PlanError, parse_plan, parse_review

log = logging.getLogger("orchestrator")

# Résultats possibles d'une relecture
OK, REDO, TAKEOVER = "ok", "redo", "takeover"
BUDGET_MSG = "Budget de la mission atteint"


# --- Planification ------------------------------------------------------

def plan_mission(mission):
    """Demande le plan à Claude et crée les sous-tâches. La mission passe en `planned` (à valider)."""
    Mission.objects.filter(pk=mission.pk).update(status=MissionStatus.PLANNING, error="")
    notify.push_mission(mission.pk)
    mission.refresh_from_db()
    if over_budget(mission):
        return _fail_mission(mission, f"{BUDGET_MSG} : planification impossible. Augmentez le budget.")
    lead = router.lead_model()
    domain = mission.domain if mission.domain_id and mission.domain.active else None
    kinds = set(router.load_rules()["rules"]) | agents.agent_kinds(domain) | settings.MEDIA_KINDS | tools.kinds()
    kinds |= set((domain.rules or {}) if domain else {}) | {"other"}
    try:
        res, _, _ = logged_call(
            mission_id=mission.pk,
            role=CallRole.PLAN,
            model=lead,
            system=prompts.planner_system(
                kinds, settings.MAX_SUBTASKS, agents.catalog(domain), tools.catalog(),
                missionfiles.planner_block(mission.pk), domain,
            ),
            prompt=mission.prompt,
            json_schema=PLAN_SCHEMA,
            effort=settings.CLAUDE_PLAN_EFFORT,
        )
    except connectors.ConnectorError as e:
        return _fail_mission(mission, f"Planification impossible : {e}")
    try:
        plan = parse_plan(res.text)
    except PlanError as e:
        return _fail_mission(mission, f"Plan invalide : {e}")

    with transaction.atomic():
        mission.refresh_from_db()
        mission.subtasks.all().delete()
        SubTask.objects.bulk_create(
            SubTask(mission=mission, position=i, agent=agents.for_kind(st["kind"], domain), **st)
            for i, st in enumerate(plan)
        )
        mission.plan = plan
        mission.status = MissionStatus.PLANNED
        mission.error = ""
        mission.result = ""
        mission.save(update_fields=["plan", "status", "error", "result", "updated_at"])
    notify.push_mission(mission.pk, reload=True)
    log.info("Mission %s planifiée : %d sous-tâches", mission.pk, len(plan))
    return mission


def _fail_mission(mission, message):
    log.warning("Mission %s : %s", mission.pk, message)
    mission.refresh_from_db()
    mission.status = MissionStatus.FAILED
    mission.error = message
    mission.save(update_fields=["status", "error", "updated_at"])
    notify.push_mission(mission.pk, reload=True)
    return mission


# --- Exécution ----------------------------------------------------------

def claim(subtask_id, resume=False):
    """Passe la sous-tâche en `running` si elle attend encore. Évite les doubles exécutions.

    resume=True (tâche redistribuée après l'arrêt d'un worker) autorise la reprise d'une sous-tâche restée `running`.
    """
    allowed = [SubTaskStatus.PENDING, SubTaskStatus.QUEUED] + ([SubTaskStatus.RUNNING] if resume else [])
    n = SubTask.objects.filter(pk=subtask_id, status__in=allowed).update(status=SubTaskStatus.RUNNING)
    return n == 1


def _rel(path, root):
    return path.relative_to(root) if path.is_relative_to(root) else path.name


def _file_groups(files, model, wants_json):
    """Un modèle de vision local lit mal plusieurs documents d'un coup (glm-ocr n'en lit qu'un seul) :
    un appel par fichier visuel (PDF ou image), les autres fichiers accompagnant chaque appel."""
    if wants_json or not (model.vision and model.basket == Basket.LOCAL):
        return [files]
    visual = [f for f in files if f.suffix.lower() == ".pdf" or f.suffix.lower() in missionfiles.IMAGE_EXT]
    if len(visual) < 2:
        return [files]
    others = [f for f in files if f not in visual]
    return [others + [f] for f in visual]


def execute_subtask(st, resume=False):
    """Essaie les modèles candidats dans l'ordre de repli. Termine en `to_review`, `done`, `failed` ou `budget_blocked`.

    Les modèles payants (cloud, Claude) sont sautés quand le budget de la mission est atteint ; le local reste gratuit.
    """
    if not claim(st.pk, resume=resume):
        st.refresh_from_db()
        return st
    st.refresh_from_db()
    notify.push_subtask(st.pk)
    deps = dependencies_of(st)
    files = missionfiles.subtask_files(st)
    mission_root = artifacts.mission_dir(st.mission_id)
    workdir = artifacts.area(st.mission_id, "work") / st.ref
    system = st.agent.system_prompt if st.agent_id and st.agent.active else prompts.EXECUTOR
    errors, blocked = [], False
    for model in router.candidates(st):
        if model.basket in (Basket.CLOUD, Basket.CLAUDE) and over_budget(st.mission):
            blocked = True
            errors.append(f"{model} : {BUDGET_MSG.lower()}")
            continue
        mechanical = router.is_tool(model) or router.is_comfy(model)
        wants_json = bool(st.outputs) and not mechanical
        role = CallRole.TAKEOVER if model.basket == Basket.CLAUDE else CallRole.EXEC
        groups = [files] if mechanical else _file_groups(files, model, wants_json)
        texts, tokens_in, tokens_out, cost = [], 0, 0, 0
        try:
            for group in groups:
                block, images = ("", [])
                if group and not mechanical:
                    block, images = missionfiles.attachments(group, mission_root, vision=model.vision)
                prompt = prompts.execution_prompt(
                    st, deps, settings.DEP_RESULT_CHARS, block,
                    missionfiles.output_instruction(st.outputs) if wants_json else "",
                )
                res, c, _ = logged_call(
                    mission_id=st.mission_id, subtask_id=st.pk, role=role, model=model,
                    system=system, prompt=prompt, workdir=workdir, files=group, images=images or None,
                    json_schema=missionfiles.output_schema(st.outputs) if wants_json and model.basket != Basket.CLOUD else None,
                )
                texts.append((group, res.text))
                tokens_in += res.tokens_in
                tokens_out += res.tokens_out
                cost += c
        except connectors.ConnectorError as e:
            log.warning("Sous-tâche %s : échec sur %s (%s), repli", st.pk, model, e)
            errors.append(f"{model} : {e}")
            continue
        if len(groups) == 1:
            text = texts[0][1]
        else:  # un appel par document : on les remet bout à bout, chacun sous son nom de fichier
            text = "\n\n".join(f"### {_rel(g[-1], mission_root)}\n{t}" for g, t in texts)
        if wants_json:
            result, produced = missionfiles.parse_output(text, st.outputs)
            written = missionfiles.write_outputs(st.mission_id, st.ref, produced)
            text = result + ("\n\nFichiers produits :\n" + "\n".join(f"- {w}" for w in written) if written else "")
        st.model = model
        st.result = text
        st.tokens_in += tokens_in
        st.tokens_out += tokens_out
        st.cost_usd += cost
        st.error = ""
        # Pas de relecture par Claude pour son propre travail, ni pour un outil (mécanique, sans interprétation),
        # ni pour des fichiers média (la validation visuelle par Claude viendra avec le domaine Visuels produits).
        st.status = SubTaskStatus.DONE if model.basket == Basket.CLAUDE or mechanical else SubTaskStatus.TO_REVIEW
        st.save()
        notify.push_subtask(st.pk)
        return st
    st.status = SubTaskStatus.BUDGET_BLOCKED if blocked else SubTaskStatus.FAILED
    st.error = "\n".join(errors) or "Aucun modèle disponible pour cette sous-tâche"
    st.save()
    notify.push_subtask(st.pk)
    return st


# --- Relecture ----------------------------------------------------------

def review_subtask(st):
    """Claude relit : ok -> done ; redo -> pending (au plus MAX_REDO fois) ; sinon Claude reprend la tâche."""
    st.refresh_from_db()
    if st.status != SubTaskStatus.TO_REVIEW:
        return None
    try:
        return _review(st)
    finally:
        notify.push_subtask(st.pk)


def _block(st, message):
    st.status = SubTaskStatus.BUDGET_BLOCKED
    st.error = message
    st.save()
    return None


def _review(st):
    if over_budget(st.mission):
        return _block(st, f"{BUDGET_MSG} : relecture par Claude impossible. Augmentez le budget puis relancez.")
    lead = router.lead_model()
    try:
        res, _, entry = logged_call(
            mission_id=st.mission_id, subtask_id=st.pk, role=CallRole.REVIEW, model=lead,
            system=prompts.REVIEWER, prompt=prompts.review_prompt(st, missionfiles.produced_block(st)),
            json_schema=REVIEW_SCHEMA, effort=settings.CLAUDE_REVIEW_EFFORT,
            reviewed_model_name=st.model.name if st.model else "",
        )
        review = parse_review(res.text)
    except (connectors.ConnectorError, PlanError) as e:
        st.status = SubTaskStatus.FAILED
        st.error = f"Relecture impossible : {e}"
        st.save()
        return None
    entry.verdict = review["verdict"]
    entry.save(update_fields=["verdict"])

    if review["verdict"] == OK:
        st.status = SubTaskStatus.DONE
        st.feedback = ""
        st.error = ""
        st.save()
        return OK

    if review["verdict"] == REDO and st.attempts < settings.MAX_REDO:
        st.attempts += 1
        st.feedback = review["feedback"]
        st.status = SubTaskStatus.PENDING
        st.save()
        return REDO

    # takeover explicite, ou trop de corrections : Claude reprend lui-même.
    if review["feedback"]:
        st.feedback = review["feedback"]
    if review["verdict"] == TAKEOVER and review["final"]:
        st.result = review["final"]
    else:
        if over_budget(st.mission):
            st.save()
            return _block(st, f"{BUDGET_MSG} : reprise par Claude impossible. Augmentez le budget puis relancez.")
        try:
            res, c, _ = logged_call(
                mission_id=st.mission_id, subtask_id=st.pk, role=CallRole.TAKEOVER, model=lead,
                system=prompts.TAKEOVER,
                prompt=prompts.takeover_prompt(st, dependencies_of(st), settings.DEP_RESULT_CHARS)
                + ("\n\n" + missionfiles.attachments(missionfiles.subtask_files(st), artifacts.mission_dir(st.mission_id))[0]
                   if missionfiles.subtask_files(st) else ""),
            )
        except connectors.ConnectorError as e:
            st.status = SubTaskStatus.FAILED
            st.error = f"Reprise par Claude impossible : {e}"
            st.save()
            return None
        st.result = res.text
        st.tokens_in += res.tokens_in
        st.tokens_out += res.tokens_out
        st.cost_usd += c
    st.model = lead
    st.status = SubTaskStatus.DONE
    st.error = ""
    st.save()
    return TAKEOVER


# --- Relance manuelle ---------------------------------------------------

RETRYABLE = {SubTaskStatus.FAILED, SubTaskStatus.BUDGET_BLOCKED, SubTaskStatus.REJECTED}


def retry_subtask(st):
    """Relance une sous-tâche en échec ou bloquée. Si un résultat existe déjà, on reprend à la relecture.

    Renvoie "review" ou "execute" selon l'étape à relancer. La mission repasse en cours.
    """
    if st.status not in RETRYABLE:
        raise ValueError(f"Seule une sous-tâche en échec, bloquée ou rejetée peut être relancée (statut : {st.status})")
    stage = "review" if st.result and st.model_id and st.model.basket != Basket.CLAUDE else "execute"
    st.status = SubTaskStatus.TO_REVIEW if stage == "review" else SubTaskStatus.PENDING
    st.error = ""
    st.save()
    Mission.objects.filter(pk=st.mission_id).exclude(status=MissionStatus.RUNNING).update(
        status=MissionStatus.RUNNING, error=""
    )
    notify.push_subtask(st.pk)
    notify.push_mission(st.mission_id)
    return stage


# --- Dépendances et progression -----------------------------------------

ACTIVE = {SubTaskStatus.QUEUED, SubTaskStatus.RUNNING, SubTaskStatus.TO_REVIEW}


def dependencies_of(st):
    if not st.depends_on:
        return []
    deps = {d.ref: d for d in SubTask.objects.filter(mission_id=st.mission_id, ref__in=st.depends_on)}
    return [deps[r] for r in st.depends_on if r in deps]


def ready_subtasks(mission_id):
    """Sous-tâches en attente dont toutes les dépendances sont validées."""
    subtasks = list(SubTask.objects.filter(mission_id=mission_id).select_related("model", "agent"))
    done = {s.ref for s in subtasks if s.status == SubTaskStatus.DONE}
    return [s for s in subtasks if s.status == SubTaskStatus.PENDING and set(s.depends_on) <= done]


def finish_mission_if_complete(mission_id):
    """Fait avancer l'état de la mission quand plus rien ne peut s'exécuter.

    Renvoie None (encore du travail), "assemble" (tout est validé, assemblage à lancer), "done" ou "failed".
    """
    subtasks = list(SubTask.objects.filter(mission_id=mission_id))
    if not subtasks or any(s.status in ACTIVE for s in subtasks):
        return None
    by_ref = {s.ref: s for s in subtasks}
    pending = [s for s in subtasks if s.status == SubTaskStatus.PENDING]
    if pending:
        # Encore des sous-tâches en attente : soit elles sont prêtes (à lancer), soit bloquées par une dépendance en échec.
        if any(all(by_ref[d].status == SubTaskStatus.DONE for d in s.depends_on if d in by_ref) for s in pending):
            return None
        stuck = sorted({d for s in pending for d in s.depends_on if d in by_ref and by_ref[d].status in TERMINAL_STATUSES
                        and by_ref[d].status != SubTaskStatus.DONE})
        n = Mission.objects.filter(pk=mission_id, status=MissionStatus.RUNNING).update(
            status=MissionStatus.FAILED,
            error=f"{len(pending)} sous-tâche(s) en attente de dépendances en échec : {', '.join(stuck)}. "
                  "Relancez-les pour reprendre la mission.",
        )
        if n:
            notify.push_mission(mission_id)
        return "failed"
    if not all(s.status in (SubTaskStatus.DONE, SubTaskStatus.REJECTED) for s in subtasks):
        n = Mission.objects.filter(pk=mission_id, status=MissionStatus.RUNNING).update(status=MissionStatus.FAILED)
        if n:
            notify.push_mission(mission_id)
        return "failed"
    validated = [s for s in subtasks if s.status == SubTaskStatus.DONE]
    if len(validated) == 1:
        Mission.objects.filter(pk=mission_id, status=MissionStatus.RUNNING).update(
            status=MissionStatus.DONE, result=validated[0].result, error=""
        )
        missionfiles.publish(Mission.objects.get(pk=mission_id))
        notify.push_mission(mission_id)
        return "done"
    return "assemble"


def assemble_mission(mission_id, use_claude=True):
    """Assemblage final par Claude. Sans Claude (budget, panne, ou use_claude=False), le livrable est la suite des résultats."""
    if not Mission.objects.filter(pk=mission_id, status=MissionStatus.RUNNING).update(status=MissionStatus.ASSEMBLING):
        return None  # déjà pris en charge ailleurs
    notify.push_mission(mission_id)
    mission = Mission.objects.get(pk=mission_id)
    subtasks = list(mission.subtasks.filter(status=SubTaskStatus.DONE).order_by("position", "id"))
    note = ""
    if not use_claude:
        note = "Assemblage par Claude désactivé"
    elif over_budget(mission):
        note = f"{BUDGET_MSG} : assemblage par Claude impossible"
    else:
        try:
            res, _, _ = logged_call(
                mission_id=mission.pk, role=CallRole.ASSEMBLE, model=router.lead_model(),
                system=prompts.ASSEMBLER,
                prompt=prompts.assemble_prompt(mission, subtasks, settings.ASSEMBLE_RESULT_CHARS),
                effort=settings.CLAUDE_REVIEW_EFFORT,
            )
            mission.result = res.text
        except (connectors.ConnectorError, router.RoutingError) as e:
            note = f"Assemblage par Claude impossible : {e}"
    if note:
        mission.result = "\n\n".join(f"## {s.ref} — {s.kind}\n\n{s.result}" for s in subtasks)
        mission.error = note + " ; livrable = résultats des sous-tâches mis bout à bout."
    else:
        mission.error = ""
    mission.status = MissionStatus.DONE
    mission.save(update_fields=["result", "error", "status", "updated_at"])
    missionfiles.publish(mission)
    notify.push_mission(mission.pk)
    return mission


def start_mission(mission):
    """Validation du plan par l'utilisateur."""
    if mission.status != MissionStatus.PLANNED:
        raise ValueError(f"La mission doit être en statut 'planned' (actuel : {mission.status})")
    mission.status = MissionStatus.RUNNING
    mission.save(update_fields=["status", "updated_at"])
    notify.push_mission(mission.pk)


def run_mission_sequential(mission, on_step=None, review=True):
    """Exécution séquentielle (ligne de commande), dans l'ordre des dépendances, puis assemblage.

    review=False (missions de référence) : résultats acceptés sans relecture ni assemblage par Claude.
    """
    start_mission(mission)
    while True:
        ready = ready_subtasks(mission.pk)
        if not ready:
            break
        st = ready[0]
        while True:
            execute_subtask(st)
            if on_step:
                on_step(st, "exec")
            if st.status != SubTaskStatus.TO_REVIEW:
                break
            if not review:
                SubTask.objects.filter(pk=st.pk).update(status=SubTaskStatus.DONE)
                st.refresh_from_db()
                break
            verdict = review_subtask(st)
            st.refresh_from_db()
            if on_step:
                on_step(st, verdict or "review_failed")
            if verdict != REDO:
                break
    if finish_mission_if_complete(mission.pk) == "assemble":
        assemble_mission(mission.pk, use_claude=review)
    mission.refresh_from_db()
    return mission
