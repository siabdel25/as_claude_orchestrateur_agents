"""Outils classiques (sans modèle d'IA) : exécutants de type « tool », essayés avant les modèles.

Un outil = une fonction Python déclarée avec les types de sous-tâches qu'elle couvre. Il lit les fichiers
d'entrée de la sous-tâche et écrit ses résultats dans `work/<ref>/`. Il est rapide, gratuit et sans erreur
d'interprétation ; un modèle n'intervient qu'ensuite, là où il faut comprendre ou rédiger.
"""
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .connectors.base import CallResult, ConnectorError

PREFIX = "tool:"


@dataclass(frozen=True)
class Tool:
    name: str
    kinds: tuple
    description: str
    run: callable = field(compare=False)


def _pdfs(files):
    pdfs = [f for f in files if f.suffix.lower() == ".pdf"]
    if not pdfs:
        raise ConnectorError("Aucun fichier PDF en entrée")
    return pdfs


def _summary(written, texts, limit=12000):
    body = "\n\n".join(f"### {name}\n{text}" for name, text in texts)
    if len(body) > limit:
        body = body[:limit] + f"\n[… {len(body) - limit} caractères coupés ; texte complet dans les fichiers]"
    listing = "\n".join(f"- {p}" for p in written)
    return f"Fichiers produits :\n{listing}\n\n{body}"


def extract_pdf_text(path, max_pages=None):
    """Texte d'un PDF natif, page par page (vide pour une page scannée)."""
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        pages = pdf.pages if max_pages is None else pdf.pages[:max_pages]
        return [(page.extract_text() or "").strip() for page in pages]


def pdf_text(files, workdir, mission_root):
    written, texts, empty = [], [], []
    for f in _pdfs(files):
        try:
            pages = extract_pdf_text(f)
        except Exception as e:  # PDF corrompu ou chiffré : message clair, repli vers un autre exécutant
            raise ConnectorError(f"Lecture impossible de {f.name} : {e.__class__.__name__}") from e
        text = "\n\n".join(f"[page {i}]\n{t}" for i, t in enumerate(pages, 1) if t)
        if not text.strip():
            empty.append(f.name)
            continue
        out = workdir / f"{f.stem}.txt"
        out.write_text(text, encoding="utf-8")
        written.append(out.relative_to(mission_root))
        texts.append((f.name, text))
    if empty and not texts:
        raise ConnectorError(f"Aucun texte extractible (PDF scanné ?) : {', '.join(empty)} — OCR nécessaire")
    note = f"\n\nSans texte (OCR nécessaire) : {', '.join(empty)}" if empty else ""
    return _summary(written, texts) + note


def pdf_ocr(files, workdir, mission_root):
    if shutil.which("tesseract") is None:
        raise ConnectorError("OCR indisponible : Tesseract n'est pas installé (présent dans l'image Docker)")
    import ocrmypdf

    written, texts = [], []
    for f in _pdfs(files):
        sidecar = workdir / f"{f.stem}.ocr.txt"
        out_pdf = workdir / f"{f.stem}.ocr.pdf"
        try:
            ocrmypdf.ocr(f, out_pdf, language=["fra", "eng"], sidecar=sidecar, skip_text=True, progress_bar=False)
        except Exception as e:
            raise ConnectorError(f"OCR impossible sur {f.name} : {e.__class__.__name__}: {e}") from e
        text = sidecar.read_text(encoding="utf-8", errors="replace").strip()
        written += [out_pdf.relative_to(mission_root), sidecar.relative_to(mission_root)]
        texts.append((f.name, text))
    return _summary(written, texts)


REGISTRY = {
    t.name: t
    for t in (
        Tool("pdf_text", ("pdf_text", "ocr", "extraction_texte"), "Extrait le texte des PDF natifs (pdfplumber)", pdf_text),
        Tool("pdf_ocr", ("ocr", "pdf_text"), "OCR des PDF scannés, texte + PDF cherchable (OCRmyPDF, Tesseract fra+eng)",
             pdf_ocr),
    )
}


def get(model_name):
    return REGISTRY.get(model_name[len(PREFIX):]) if model_name.startswith(PREFIX) else None


def covers(model_name, kind):
    tool = get(model_name)
    return tool is not None and kind in tool.kinds


def kinds():
    return {k for t in REGISTRY.values() for k in t.kinds}


def catalog():
    return "\n".join(f"- {PREFIX}{t.name} (types : {', '.join(t.kinds)}) : {t.description}" for t in REGISTRY.values())


def call_tool(model_name, *, files, workdir):
    tool = get(model_name)
    if tool is None:
        raise ConnectorError(f"Outil inconnu : {model_name}")
    if workdir is None:
        raise ConnectorError("Dossier de travail manquant pour un outil")
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    text = tool.run([Path(f) for f in files or []], workdir, workdir.parent.parent)
    return CallResult(text, 0, 0, model_name)
