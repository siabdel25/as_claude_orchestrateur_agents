"""Prépare la démo : clients fictifs, utilisatrice de test et une mission préchargée (plan B hors ligne).

    python manage.py seed_demo --data /demo/data [--force]

La mission préchargée reprend les factures fictives et les valeurs attendues du jeu de données : elle montre l'écran
final (kanban, fichiers, livrables) sans attendre les modèles. Ses résultats sont les valeurs de référence, pas la
sortie d'un modèle : aucune ligne n'est ajoutée au journal d'appels, et la mission est signalée comme préchargée.
"""
import json
import os
import shutil
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils.text import slugify

from orchestrator import artifacts, missionfiles
from orchestrator.models import Agent, Client, Domain, Mission, MissionStatus, SubTask, SubTaskStatus

MARK = "[DÉMO préchargée]"
CLIENTS = ["Verdier Équipements Pro (démo)", "Cabinet Lemaire (démo)", "Boutique Rivage (démo)"]
NOTE = "Résultat préchargé pour la démonstration (valeurs de référence du jeu de données, pas la sortie d'un modèle)."
AGENT_FOR_KIND = {"ocr": "ocr-reader", "extraction": "extractor"}


def fr(v):
    return f"{v:,.2f}".replace(",", " ").replace(".", ",")


class Command(BaseCommand):
    help = "Crée les clients fictifs, l'utilisatrice de démo (HARNESS_DEMO_USER / _PASSWORD) et la mission préchargée."

    def add_arguments(self, parser):
        parser.add_argument("--data", default="/demo/data", help="Dossier généré par generate_fake_data.py")
        parser.add_argument("--force", action="store_true", help="Recréer la mission préchargée")

    def handle(self, data="/demo/data", force=False, **_):
        data = Path(data)
        factures = sorted((data / "factures").glob("*.pdf"))
        expected_file = data / "attendu" / "factures.json"
        if not factures or not expected_file.is_file():
            raise CommandError(f"Données de démo absentes dans {data} (lancez generate_fake_data.py).")
        expected = json.loads(expected_file.read_text(encoding="utf-8"))

        User = get_user_model()
        admin = User.objects.filter(is_superuser=True).order_by("id").first()
        if admin is None:
            raise CommandError("Aucun administrateur : lancez ensure_admin d'abord.")

        for name in CLIENTS:
            Client.objects.get_or_create(slug=slugify(name), defaults={"name": name})
        self._guest(User)

        existing = Mission.objects.filter(prompt__startswith=MARK)
        if existing.exists():
            if not force:
                self.stdout.write("Mission préchargée déjà présente : ignorée (--force pour la recréer).")
                return
            for m in existing:
                shutil.rmtree(artifacts.mission_dir(m.pk), ignore_errors=True)
                m.delete()
        mission = self._mission(admin, factures, expected)
        self.stdout.write(self.style.SUCCESS(f"Mission préchargée {mission.pk} créée ({len(factures)} factures)."))

    def _guest(self, User):
        user, password = os.environ.get("HARNESS_DEMO_USER", "").strip(), os.environ.get("HARNESS_DEMO_PASSWORD", "")
        if not user or len(password) < 12:
            self.stdout.write("Utilisatrice de démo non créée (HARNESS_DEMO_USER / HARNESS_DEMO_PASSWORD de 12 caractères).")
            return
        if not User.objects.filter(username=user).exists():
            User.objects.create_user(username=user, password=password)
            self.stdout.write(f"Utilisatrice « {user} » créée (sans droits d'administration).")

    def _mission(self, owner, factures, expected):
        client = Client.objects.get(name=CLIENTS[0])
        domain = Domain.objects.filter(slug="documents").first()
        rows = [{k: e[k] for k in ("numero", "date", "client", "total_ht", "tva", "total_ttc", "echeance")} for e in expected]
        table = "\n".join(f"| {r['numero']} | {r['date']} | {r['client']} | {fr(r['total_ht'])} | {fr(r['tva'])} | "
                          f"{fr(r['total_ttc'])} | {r['echeance']} |" for r in rows)
        total = sum(r["total_ttc"] for r in rows)
        livrable = (f"# Factures du mois (démo)\n\n_{NOTE}_\n\n"
                    "| Numéro | Date | Client | HT | TVA | TTC | Échéance |\n|---|---|---|---:|---:|---:|---|\n"
                    f"{table}\n\n**Total TTC : {fr(total)} EUR** pour {len(rows)} factures.\n")
        mission = Mission.objects.create(
            owner=owner, client=client, domain=domain, status=MissionStatus.DONE, result=livrable,
            prompt=f"{MARK} Pour chaque facture fournie, extrais en JSON : numéro, date, client, "
                   "total HT, TVA, total TTC, échéance.",
        )
        target = artifacts.area(mission.pk, "input")
        for f in factures:
            shutil.copy2(f, artifacts.unique_name(target, f.name))
        scans = sum("scan" in f.name for f in factures)
        plan = [
            {"ref": "texte", "kind": "pdf_text", "instruction": "Extraire le texte des factures PDF natives.", "acceptance": "",
             "sensitive": True, "depends_on": [], "inputs": ["input/*.pdf"], "outputs": []},
            {"ref": "ocr", "kind": "ocr", "instruction": "Lire les factures scannées (sans texte).", "acceptance": "",
             "sensitive": True, "depends_on": [], "inputs": ["input/*.pdf"], "outputs": []},
            {"ref": "champs", "kind": "extraction", "instruction": "Extraire les champs de chaque facture en JSON.",
             "acceptance": "Une entrée par facture, montants exacts.", "sensitive": True, "depends_on": ["texte", "ocr"],
             "inputs": [], "outputs": ["factures.json"]},
        ]
        results = {
            "texte": f"{NOTE}\n\nTexte lu sur {len(factures) - scans} factures natives ; "
                     f"{scans} scans sans texte (OCR nécessaire).",
            "ocr": f"{NOTE}\n\n{scans} factures scannées lues.",
            "champs": f"{NOTE}\n\n{len(rows)} factures extraites.\n\nFichiers produits :\n- work/champs/factures.json",
        }
        mission.plan = plan
        mission.save(update_fields=["plan"])
        for i, st in enumerate(plan):
            SubTask.objects.create(
                mission=mission, position=i, status=SubTaskStatus.DONE, result=results[st["ref"]],
                agent=Agent.objects.filter(slug=AGENT_FOR_KIND.get(st["kind"], "")).first(), **st,
            )
        missionfiles.write_outputs(mission.pk, "champs", [("factures.json", json.dumps(rows, ensure_ascii=False, indent=2))])
        missionfiles.publish(mission)
        return mission
