#!/usr/bin/env python3
"""Génère les données fictives de la démo Harness (aucune donnée réelle).

    python generate_fake_data.py --out ./data [--seed 2026]

Produit, de façon reproductible (même graine = mêmes fichiers) :
  factures/   8 factures PDF : 5 « natives » (texte) et 3 « scannées » (image seule, légèrement penchée et bruitée)
  contrats/   2 contrats de prestation (PDF natif, 2 pages)
  images/produits/   6 photos produit fictives (PNG)
  images/tickets/    2 tickets de caisse photographiés (JPEG)
  notes/      1 compte rendu de réunion (Markdown)
  attendu/    les valeurs attendues (JSON) : de quoi noter les résultats des modèles
Tous les PDF portent la mention « Document fictif ».
"""
import argparse
import datetime as dt
import json
import random
import shutil
import time
from io import BytesIO
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

MENTION = "Document fictif généré pour la démonstration Harness - sans valeur commerciale"

EMETTEUR = {"nom": "Verdier Équipements Pro", "adresse": "12 rue des Tanneurs, 69002 Lyon", "siret": "123 456 789 00012"}
CLIENTS = [
    ("Café des Arts", "8 place Carnot, 69002 Lyon"), ("Boulangerie Soleil", "41 avenue Foch, 38000 Grenoble"),
    ("Atelier Nguyen-Perrin", "3 impasse des Lilas, 42000 Saint-Étienne"), ("Librairie du Port", "17 quai Saint-Antoine, 69002 Lyon"),
    ("Cabinet Lemaire", "25 rue Garibaldi, 69003 Lyon"), ("Fleuriste Marguerite", "6 rue de la République, 73000 Chambéry"),
    ("Garage Delmas", "102 route de Vienne, 69008 Lyon"), ("Studio Aurore", "9 rue Mercière, 69002 Lyon"),
]
ARTICLES = [
    ("Bouilloire inox 1,7 L", 59.90), ("Service à thé complet", 129.00), ("Filtres papier (x100)", 4.50),
    ("Machine à café pro", 489.00), ("Moulin à café manuel", 34.50), ("Tasses espresso (x6)", 24.00),
    ("Plateau de service", 18.90), ("Balance de précision", 42.00), ("Thermos 1 L", 27.50), ("Carafe filtrante", 19.90),
]
NATIVES, SCANS = 5, 3  # factures


def money(v):
    return f"{v:,.2f}".replace(",", " ").replace(".", ",")


def fdate(d):
    return d.strftime("%d/%m/%Y")


def seeded_noise(rng, size):
    """Bruit de scan tiré de la graine (Image.effect_noise ne l'est pas : fichiers non reproductibles)."""
    return Image.frombytes("L", size, rng.randbytes(size[0] * size[1]))


def font(name, size):
    for base in ("/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu", "/Library/Fonts"):
        p = Path(base) / name
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size=size)


# --- Factures --------------------------------------------------------------

def make_invoices(rng):
    clients = rng.sample(CLIENTS, NATIVES + SCANS)
    out = []
    for i, (name, addr) in enumerate(clients):
        lines = []
        for label, pu in rng.sample(ARTICLES, rng.randint(1, 4)):
            lines.append({"designation": label, "qte": rng.randint(1, 5), "pu": pu})
        ht = round(sum(ln["qte"] * ln["pu"] for ln in lines), 2)
        tva = round(ht * 0.2, 2)
        date = dt.date(2026, 11, rng.randint(2, 27))
        out.append({
            "numero": f"FA-2026-{201 + i}", "date": fdate(date), "client": name, "adresse": addr, "lignes": lines,
            "total_ht": ht, "tva": tva, "total_ttc": round(ht + tva, 2), "echeance": fdate(date + dt.timedelta(days=30)),
        })
    return out


def invoice_pdf(inv):
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)  # invariant : pas de date ni d'identifiant aléatoire dans le PDF
    w, h = A4
    c.setFont("Helvetica-Bold", 16)
    c.drawString(20 * mm, h - 25 * mm, EMETTEUR["nom"])
    c.setFont("Helvetica", 9)
    c.drawString(20 * mm, h - 31 * mm, EMETTEUR["adresse"])
    c.drawString(20 * mm, h - 36 * mm, f"SIRET {EMETTEUR['siret']}")
    c.setFont("Helvetica-Bold", 20)
    c.drawRightString(w - 20 * mm, h - 25 * mm, f"FACTURE N° {inv['numero']}")
    c.setFont("Helvetica", 11)
    c.drawRightString(w - 20 * mm, h - 33 * mm, f"Date : {inv['date']}")
    c.drawString(120 * mm, h - 55 * mm, f"Client : {inv['client']}")
    c.setFont("Helvetica", 9)
    c.drawString(120 * mm, h - 60 * mm, inv["adresse"])
    y = h - 85 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(20 * mm, y, "Désignation")
    c.drawString(110 * mm, y, "Qté")
    c.drawString(130 * mm, y, "PU HT")
    c.drawRightString(w - 20 * mm, y, "Total HT")
    c.line(20 * mm, y - 2 * mm, w - 20 * mm, y - 2 * mm)
    c.setFont("Helvetica", 10)
    for ln in inv["lignes"]:
        y -= 8 * mm
        c.drawString(20 * mm, y, ln["designation"])
        c.drawString(110 * mm, y, str(ln["qte"]))
        c.drawString(130 * mm, y, money(ln["pu"]))
        c.drawRightString(w - 20 * mm, y, money(ln["qte"] * ln["pu"]))
    y -= 14 * mm
    for label, val, bold in (("Total HT", inv["total_ht"], False), ("TVA 20 %", inv["tva"], False), ("Total TTC", inv["total_ttc"], True)):
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 11)
        c.drawString(110 * mm, y, f"{label} :")
        c.drawRightString(w - 20 * mm, y, f"{money(val)} EUR")
        y -= 7 * mm
    c.setFont("Helvetica", 10)
    c.drawString(20 * mm, y - 6 * mm, f"Échéance : {inv['echeance']}")
    c.drawString(20 * mm, y - 12 * mm, "Paiement par virement à 30 jours.")
    c.setFont("Helvetica-Oblique", 7)
    c.drawCentredString(w / 2, 12 * mm, MENTION)
    c.showPage()
    c.save()
    return buf.getvalue()


def scanned_pdf(pdf_bytes, rng, scale=3.0):
    """Rend la page en image, la penche, la salit, et la remet dans un PDF sans texte (comme un scan)."""
    pdf = pdfium.PdfDocument(pdf_bytes)
    try:
        img = pdf[0].render(scale=scale).to_pil().convert("L")
    finally:
        pdf.close()
    img = img.rotate(rng.uniform(-1.2, 1.2), resample=Image.BICUBIC, fillcolor=255)
    noise = seeded_noise(rng, img.size)
    img = Image.blend(img, noise, 0.07).filter(ImageFilter.GaussianBlur(0.7))
    img = img.point(lambda p: min(255, int(p * 1.08)))
    buf = BytesIO()
    fixed = time.strptime("2026-11-30", "%Y-%m-%d")  # date figée : sinon Pillow écrit l'heure courante
    img.save(buf, "PDF", resolution=72.0 * scale, quality=72, creationDate=fixed, modDate=fixed)
    return buf.getvalue()


# --- Contrats --------------------------------------------------------------

def make_contracts(rng):
    specs = [
        ("Contrat de prestation de maintenance informatique", "Verdier Équipements Pro", "Cabinet Lemaire", "Lyon"),
        ("Contrat de prestation de conseil en organisation", "Studio Aurore", "Boulangerie Soleil", "Grenoble"),
    ]
    out = []
    for i, (titre, presta, client, ville) in enumerate(specs):
        date = dt.date(2026, rng.randint(9, 12), rng.randint(1, 28))
        out.append({"fichier": f"contrat-{i + 1}.pdf", "titre": titre, "prestataire": presta, "client": client,
                    "date_effet": fdate(date), "duree_mois": rng.choice([12, 24, 36]),
                    "montant_mensuel_ht": float(rng.choice([450, 690, 1200, 1850])),
                    "preavis_mois": rng.choice([1, 2, 3]), "tribunal": ville})
    return out


def contract_pdf(ct):
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=22 * mm, rightMargin=22 * mm, topMargin=22 * mm, bottomMargin=20 * mm,
                            title=ct["titre"], author="Démo Harness", invariant=1)
    st = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=st["BodyText"], alignment=TA_JUSTIFY, fontSize=10.5, leading=15, spaceAfter=7)
    h = ParagraphStyle("h", parent=st["Heading3"], spaceBefore=8, spaceAfter=3)
    arts = [
        ("Article 1 - Parties", f"Le présent contrat est conclu entre {ct['prestataire']}, ci-après « le Prestataire », et {ct['client']}, "
                                f"ci-après « le Client »."),
        ("Article 2 - Objet", "Le Prestataire s'engage à fournir au Client les services décrits en annexe, avec diligence et dans le respect "
                              "des règles de l'art. Toute prestation non prévue fait l'objet d'un avenant écrit."),
        ("Article 3 - Date d'effet et durée", f"Le contrat prend effet le {ct['date_effet']} pour une durée de {ct['duree_mois']} mois, "
                                              "renouvelable par tacite reconduction pour des périodes identiques."),
        ("Article 4 - Prix et paiement", f"Le Client verse au Prestataire une redevance mensuelle de {money(ct['montant_mensuel_ht'])} EUR hors taxes. "
                                         "Les factures sont payables à trente jours. Tout retard entraîne des pénalités égales à trois fois le taux d'intérêt légal."),
        ("Article 5 - Confidentialité", "Chaque partie garde confidentielles les informations de l'autre partie dont elle a connaissance et "
                                        "s'interdit de les divulguer, pendant la durée du contrat et deux ans après son terme."),
        ("Article 6 - Responsabilité", "La responsabilité du Prestataire est limitée aux dommages directs et plafonnée au montant des sommes "
                                       "perçues au cours des douze derniers mois."),
        ("Article 7 - Résiliation", f"Chaque partie peut résilier le contrat par lettre recommandée, moyennant un préavis de {ct['preavis_mois']} mois. "
                                    "En cas de manquement grave non corrigé sous quinze jours, la résiliation est immédiate."),
        ("Article 8 - Droit applicable", f"Le contrat est soumis au droit français. Les litiges relèvent du tribunal de commerce de {ct['tribunal']}."),
    ]
    flow = [Paragraph(ct["titre"].upper(), st["Title"]), Spacer(1, 6)]
    for title, text in arts:
        flow += [Paragraph(title, h), Paragraph(text, body)]
    flow += [Spacer(1, 10), Paragraph("Fait en deux exemplaires.", body), Spacer(1, 28),
             Paragraph(f"{ct['prestataire']} &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; {ct['client']}", body)]
    flow += [Paragraph("Annexe - Description des services", h)] + [
        Paragraph(f"{n}. {t}", body) for n, t in enumerate([
            "Assistance de premier niveau par courriel, du lundi au vendredi, de 9 h à 18 h.",
            "Intervention sur site sous quarante-huit heures ouvrées en cas d'incident bloquant.",
            "Rapport d'activité trimestriel remis au Client et présenté lors d'un point de suivi.",
            "Sauvegarde mensuelle des données du Client et test de restauration semestriel.",
            "Mise à jour des équipements et des logiciels concernés, hors évolutions majeures.",
            "Conseil sur le budget annuel, les renouvellements et la conformité réglementaire.",
        ], 1)]

    def footer(cv, _doc):
        cv.setFont("Helvetica-Oblique", 7)
        cv.drawCentredString(A4[0] / 2, 10 * mm, MENTION)

    doc.build(flow, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


# --- Images ----------------------------------------------------------------

PRODUITS = [
    ("bouilloire", "Bouilloire inox 1,7 L", 59.90, "gris"), ("tasse", "Tasse en grès émaillé", 12.50, "bleu"),
    ("sac", "Sac cabas en coton", 18.00, "beige"), ("carnet", "Carnet à élastique", 9.90, "rouge"),
    ("lampe", "Lampe de bureau", 39.00, "jaune"), ("thermos", "Thermos 1 L", 27.50, "vert"),
]
COULEURS = {"gris": (150, 158, 166), "bleu": (56, 100, 170), "beige": (214, 192, 150), "rouge": (176, 52, 52),
            "jaune": (230, 190, 60), "vert": (60, 130, 96)}


def product_image(kind, label, price, color):
    W = 640
    img = Image.new("RGB", (W, W), (240, 240, 236))
    d = ImageDraw.Draw(img)
    for y in range(W):  # fond dégradé
        t = y / W
        d.line([(0, y), (W, y)], fill=(int(244 - 22 * t), int(244 - 18 * t), int(240 - 14 * t)))
    c = COULEURS[color]
    dark = tuple(int(v * 0.7) for v in c)
    d.ellipse([140, 478, 500, 524], fill=(206, 206, 200))  # ombre
    if kind == "bouilloire":
        d.rounded_rectangle([180, 230, 430, 490], 40, fill=c)
        d.polygon([(420, 300), (520, 250), (530, 270), (430, 350)], fill=c)
        d.arc([120, 250, 230, 420], 90, 270, fill=dark, width=18)
        d.rounded_rectangle([250, 190, 360, 235], 18, fill=dark)
        d.ellipse([293, 170, 318, 195], fill=dark)
    elif kind == "tasse":
        d.rounded_rectangle([200, 280, 420, 470], 30, fill=c)
        d.ellipse([200, 262, 420, 310], fill=dark)
        d.arc([380, 310, 500, 430], 270, 90, fill=c, width=20)
    elif kind == "sac":
        d.polygon([(190, 280), (450, 280), (480, 490), (160, 490)], fill=c)
        d.arc([230, 130, 410, 330], 180, 360, fill=dark, width=14)
        d.rectangle([260, 360, 380, 420], outline=dark, width=4)
    elif kind == "carnet":
        d.rounded_rectangle([210, 160, 430, 490], 14, fill=c)
        d.rectangle([380, 160, 396, 490], fill=dark)
        d.rectangle([250, 220, 390, 250], fill=(240, 232, 214))
    elif kind == "lampe":
        d.polygon([(220, 200), (420, 200), (470, 300), (170, 300)], fill=c)
        d.rectangle([312, 300, 328, 450], fill=dark)
        d.ellipse([240, 440, 400, 495], fill=dark)
    elif kind == "thermos":
        d.rounded_rectangle([250, 170, 390, 490], 26, fill=c)
        d.rounded_rectangle([262, 140, 378, 180], 12, fill=dark)
        d.rectangle([250, 300, 390, 318], fill=dark)
    d.text((W // 2, 560), label, fill=(40, 40, 40), font=font("DejaVuSans-Bold.ttf", 26), anchor="mm")
    d.text((W // 2, 600), f"{money(price)} EUR", fill=(90, 90, 90), font=font("DejaVuSans.ttf", 22), anchor="mm")
    return img


def ticket_image(rng, shop, date, items):
    W, H = 620, 120 + 38 * len(items) + 330
    img = Image.new("L", (W, H), 246)
    d = ImageDraw.Draw(img)
    mono, big = font("DejaVuSansMono.ttf", 22), font("DejaVuSansMono-Bold.ttf", 26)
    y = 30
    d.text((W // 2, y), shop, fill=20, font=big, anchor="mt")
    y += 44
    d.text((W // 2, y), f"{fdate(date)}  {rng.randint(8, 19):02d}:{rng.randint(0, 59):02d}", fill=40, font=mono, anchor="mt")
    y += 56
    total = 0.0
    for label, qte, pu in items:
        d.text((30, y), f"{label[:22]:<22}", fill=20, font=mono)
        d.text((W - 30, y), f"{qte} x {money(pu)}", fill=20, font=mono, anchor="ra")
        total += qte * pu
        y += 38
    total = round(total, 2)
    tva = round(total - total / 1.2, 2)
    y += 20
    d.line([(30, y), (W - 30, y)], fill=60, width=2)
    y += 26
    d.text((30, y), "TOTAL TTC", fill=10, font=big)
    d.text((W - 30, y), f"{money(total)} EUR", fill=10, font=big, anchor="ra")
    y += 50
    d.text((30, y), "dont TVA 20 %", fill=40, font=mono)
    d.text((W - 30, y), f"{money(tva)} EUR", fill=40, font=mono, anchor="ra")
    y += 56
    d.text((W // 2, y), "Merci de votre visite", fill=60, font=mono, anchor="mt")
    d.text((W // 2, y + 34), "Ticket fictif - démo", fill=120, font=font("DejaVuSans.ttf", 14), anchor="mt")
    img = img.rotate(rng.uniform(-2, 2), resample=Image.BICUBIC, fillcolor=246)
    img = Image.blend(img, seeded_noise(rng, img.size), 0.06).filter(ImageFilter.GaussianBlur(0.6))
    return img.convert("RGB"), total, tva


# --- Notes -----------------------------------------------------------------

NOTES = """# Compte rendu de réunion - point hebdomadaire équipe boutique

**Date :** 20/11/2026 · **Participants :** Camille Roux, Hugo Delmas, Inès Marchand, Paul Vidal (document fictif)

## Ordre du jour
1. Ventes de la semaine
2. Retard de livraison du fournisseur de bouilloires
3. Préparation du Black Friday

## Ventes de la semaine
Le chiffre d'affaires atteint 14 820 EUR, soit +6 % par rapport à la semaine précédente. Les machines à café
professionnelles représentent 41 % des ventes. Inès signale deux retours pour défaut d'emballage.

## Retard de livraison
Le fournisseur annonce 10 jours de retard sur la commande de 120 bouilloires inox. Hugo propose de commander
40 unités chez un second fournisseur, au prix de 61,50 EUR l'unité (contre 59,90 EUR). Décision : accord pour 40 unités,
à condition de recevoir la livraison avant le 28/11.

## Black Friday
- Remise de 15 % sur les moulins à café manuels et les carafes filtrantes.
- Budget publicitaire plafonné à 1 200 EUR, répartis entre newsletter et réseaux sociaux.
- Paul prépare les visuels ; Camille valide les textes.

## Actions
| Qui | Action | Échéance |
|---|---|---|
| Hugo | Passer la commande de 40 bouilloires | 22/11/2026 |
| Inès | Traiter les 2 retours et revoir l'emballage | 24/11/2026 |
| Paul | Livrer les visuels Black Friday | 25/11/2026 |
| Camille | Valider les textes et le budget | 26/11/2026 |
"""


# --- Programme -------------------------------------------------------------

def generate(out, seed):
    out = Path(out)
    for sub in ("factures", "contrats", "images/produits", "images/tickets", "notes", "attendu"):
        shutil.rmtree(out / sub, ignore_errors=True)
        (out / sub).mkdir(parents=True)
    rng = random.Random(seed)

    invoices = make_invoices(rng)
    expected_inv, files = [], []
    for i, inv in enumerate(invoices):
        pdf = invoice_pdf(inv)
        scan = i >= NATIVES
        name = f"{inv['numero']}{'-scan' if scan else ''}.pdf"
        (out / "factures" / name).write_bytes(scanned_pdf(pdf, rng) if scan else pdf)
        files.append(("factures/" + name, "scan" if scan else "natif"))
        expected_inv.append({k: inv[k] for k in ("numero", "date", "client", "total_ht", "tva", "total_ttc", "echeance")} | {"fichier": name})
    contracts = make_contracts(rng)
    for ct in contracts:
        (out / "contrats" / ct["fichier"]).write_bytes(contract_pdf(ct))
        files.append(("contrats/" + ct["fichier"], "natif"))

    expected_prod = []
    for kind, label, price, color in PRODUITS:
        product_image(kind, label, price, color).save(out / "images/produits" / f"{kind}.png")
        files.append((f"images/produits/{kind}.png", "image"))
        expected_prod.append({"fichier": f"{kind}.png", "produit": label, "couleur": color, "prix": price})
    expected_tick = []
    shops = [("Café du Marché", dt.date(2026, 11, 14)), ("Papeterie Lumière", dt.date(2026, 11, 18))]
    for n, (shop, date) in enumerate(shops, 1):
        items = [(label, rng.randint(1, 3), p) for label, p in rng.sample(ARTICLES, 3)]
        img, total, tva = ticket_image(rng, shop, date, items)
        img.save(out / "images/tickets" / f"ticket-{n}.jpg", quality=80)
        files.append((f"images/tickets/ticket-{n}.jpg", "image"))
        expected_tick.append({"fichier": f"ticket-{n}.jpg", "commerce": shop, "date": fdate(date), "total_ttc": total, "tva": tva})
    (out / "notes" / "reunion-2026-11-20.md").write_text(NOTES, encoding="utf-8")
    files.append(("notes/reunion-2026-11-20.md", "texte"))

    for name, data in (("factures", expected_inv), ("contrats", contracts), ("produits", expected_prod), ("tickets", expected_tick)):
        (out / "attendu" / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = [f"- `{path}` ({kind})" for path, kind in files]
    (out / "LISEZ-MOI.md").write_text(
        "# Données fictives de la démo Harness\n\nGénérées par `generate_fake_data.py` (graine "
        f"{seed}). Aucune donnée réelle : noms, adresses, SIRET et montants sont inventés.\n\n"
        "Les fichiers de `attendu/` donnent les bonnes réponses pour noter les résultats ; ne les joignez pas aux missions.\n\n"
        + "\n".join(manifest) + "\n", encoding="utf-8")
    return files


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="./data", help="Dossier de sortie (recréé)")
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()
    files = generate(args.out, args.seed)
    print(f"{len(files)} fichiers générés dans {args.out}")
    for path, kind in files:
        print(f"  {path:<40} {kind}")


if __name__ == "__main__":
    main()
