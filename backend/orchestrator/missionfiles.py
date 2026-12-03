"""Fichiers d'une mission : description pour le planificateur, conversion pour les modèles, résultats JSON,
publication des livrables validés dans output/ et archive zip.

Le harness lit et écrit à la place des agents, toujours dans l'espace de la mission (voir artifacts.safe_path).
"""
import base64
import fnmatch
import io
import json
import shutil
import zipfile
from pathlib import Path

from django.conf import settings

from . import artifacts
from .planning import extract_json

TEXT_EXT = {".txt", ".md", ".csv", ".json", ".xml", ".html", ".yaml", ".yml", ".log", ".py", ".js"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "result": {"type": "string"},
        "files": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "content": {"type": "string"}},
                "required": ["name", "content"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["result", "files"],
    "additionalProperties": False,
}


def _clip(text, limit):
    return text if len(text) <= limit else text[:limit] + f"\n[… {len(text) - limit} caractères coupés]"


# --- Description des entrées (planificateur) -----------------------------

def pdf_info(path):
    from .tools import extract_pdf_text

    try:
        pages = extract_pdf_text(path)
    except Exception:
        return {"pages": None, "text": False}
    return {"pages": len(pages), "text": sum(bool(t) for t in pages)}


def describe_inputs(mission_id):
    out = []
    for f in artifacts.list_files(mission_id):
        if f["area"] != "input":
            continue
        path = artifacts.safe_path(mission_id, f["path"])
        info = {"path": f["path"], "size": f["size"], "type": path.suffix.lower().lstrip(".") or "?"}
        if path.suffix.lower() == ".pdf":
            info |= pdf_info(path)
        out.append(info)
    return out


def planner_block(mission_id):
    files = describe_inputs(mission_id)
    if not files:
        return ""
    lines = []
    for f in files:
        extra = ""
        if f["type"] == "pdf":
            if f.get("pages") is None:
                extra = ", PDF illisible"
            else:
                scanned = " (scanné : OCR nécessaire)" if not f["text"] else ""
                extra = f", {f['pages']} page(s), {f['text']} avec texte{scanned}"
        lines.append(f"- {f['path']} ({f['type']}, {f['size']} o{extra})")
    return (
        "Fichiers fournis avec la mission (à citer dans `inputs` des sous-tâches qui les lisent ; les fichiers produits "
        "par une sous-tâche sont dans work/<ref>/<nom>) :\n" + "\n".join(lines)
    )


# --- Entrées d'une sous-tâche ---------------------------------------------

def subtask_files(st):
    """Fichiers lus par la sous-tâche : ses `inputs` (vérifiés), sinon tous les fichiers d'entrée de la mission
    pour une sous-tâche sans dépendance."""
    paths = st.inputs or ([] if st.depends_on else [f["path"] for f in artifacts.list_files(st.mission_id)
                                                      if f["area"] == "input"])
    files = []
    known = None
    for p in paths:
        if any(c in p for c in "*?["):  # joker : tous les fichiers de la mission qui correspondent
            if known is None:
                known = [f["path"] for f in artifacts.list_files(st.mission_id)]
            for rel in fnmatch.filter(known, p):
                try:
                    files.append(artifacts.safe_path(st.mission_id, rel))
                except artifacts.UnsafePath:
                    continue
            continue
        try:
            target = artifacts.safe_path(st.mission_id, p)
        except artifacts.UnsafePath:
            continue
        if target.is_file():
            files.append(target)
        elif target.is_dir():
            files += sorted(x for x in target.rglob("*") if x.is_file())
    return files


def render_pdf_pages(path, max_pages, scale=2.0):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        images = []
        for i in range(min(len(pdf), max_pages)):
            buf = io.BytesIO()
            pdf[i].render(scale=scale).to_pil().save(buf, format="PNG")
            images.append(base64.b64encode(buf.getvalue()).decode())
        return images, len(pdf)
    finally:
        pdf.close()


def attachments(files, mission_root, vision=False, text_limit=None, max_pages=None):
    """Convertit les fichiers pour un modèle : (bloc de texte à ajouter au prompt, images en base64)."""
    from .tools import extract_pdf_text

    text_limit = text_limit or settings.FILE_TEXT_CHARS
    max_pages = max_pages or settings.MAX_VISION_PAGES
    parts, images = [], []
    for f in files:
        rel = f.relative_to(mission_root) if f.is_relative_to(mission_root) else f.name
        ext = f.suffix.lower()
        if ext == ".pdf":
            if vision:
                imgs, total = render_pdf_pages(f, max_pages - len(images))
                images += imgs
                note = f" ({len(imgs)} page(s) sur {total} jointes en images)" if imgs else " (limite d'images atteinte)"
                parts.append(f"### {rel}{note}")
            else:
                try:
                    pages = extract_pdf_text(f)
                except Exception:
                    pages = []
                text = "\n\n".join(f"[page {i}]\n{t}" for i, t in enumerate(pages, 1) if t)
                parts.append(f"### {rel}\n{_clip(text, text_limit)}" if text
                             else f"### {rel}\n[PDF sans texte extractible : scanné, OCR nécessaire]")
        elif ext in IMAGE_EXT:
            if vision and len(images) < max_pages:
                images.append(base64.b64encode(f.read_bytes()).decode())
                parts.append(f"### {rel} (jointe en image)")
            else:
                parts.append(f"### {rel} [image non lisible par ce modèle]")
        elif ext in TEXT_EXT:
            parts.append(f"### {rel}\n{_clip(f.read_text(encoding='utf-8', errors='replace'), text_limit)}")
        else:
            parts.append(f"### {rel} [format non pris en charge pour la lecture]")
    block = "Fichiers d'entrée :\n\n" + "\n\n".join(parts) if parts else ""
    return block, images


# --- Résultats ---------------------------------------------------------

def output_schema(outputs):
    """Schéma de réponse : `files` ne peut contenir QUE les fichiers attendus (noms imposés au décodage par Ollama)."""
    schema = json.loads(json.dumps(OUTPUT_SCHEMA))
    if outputs:
        schema["properties"]["files"]["items"]["properties"]["name"] = {"type": "string", "enum": list(outputs)}
    return schema


def output_instruction(outputs):
    names = ", ".join(outputs)
    return (
        f"Fichiers à produire : {names} — exactement ceux-là, aucun autre (ne recopie pas les fichiers d'entrée).\n"
        "Le contenu de chaque fichier est complet et dans son format (ex. JSON valide pour un .json).\n"
        'Réponds uniquement en JSON : {"result": "<résumé du travail>", "files": [{"name": "<nom>", "content": "<contenu>"}]}'
    )


def parse_output(text, expected):
    """(résultat, [(nom, contenu)]). Seuls les fichiers attendus sont gardés (noms comparés sans dossier).
    Repli texte : JSON invalide → tout le texte est le résultat (et le fichier attendu s'il n'y en a qu'un)."""
    try:
        data = extract_json(text)
        if isinstance(data, dict) and isinstance(data.get("files", []), list):
            files = [(Path(str(f.get("name", "")).strip()).name, str(f.get("content", "")))
                     for f in data.get("files") or [] if isinstance(f, dict) and str(f.get("name", "")).strip()]
            if expected:
                files = [(n, c) for n, c in files if n in expected]
            return str(data.get("result") or "").strip() or "(voir les fichiers produits)", files
    except ValueError:
        pass
    return text, ([(expected[0], text)] if len(expected) == 1 else [])


def write_outputs(mission_id, ref, files):
    workdir = artifacts.area(mission_id, "work") / ref
    workdir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, content in files:
        target = workdir / (Path(name).name or "fichier.txt")
        target.write_text(content, encoding="utf-8")
        written.append(str(target.relative_to(artifacts.mission_dir(mission_id))))
    return written


def produced_files(st):
    d = artifacts.mission_dir(st.mission_id) / "work" / st.ref
    return sorted(p for p in d.rglob("*") if p.is_file()) if d.is_dir() else []


def produced_block(st, limit=None):
    """Contenu des fichiers texte produits par la sous-tâche (pour la relecture par Claude)."""
    limit = limit or settings.FILE_TEXT_CHARS
    root = artifacts.mission_dir(st.mission_id)
    parts = []
    for f in produced_files(st):
        if f.suffix.lower() in TEXT_EXT:
            parts.append(f"### {f.relative_to(root)}\n{_clip(f.read_text(encoding='utf-8', errors='replace'), limit)}")
        else:
            parts.append(f"### {f.relative_to(root)} [{f.suffix.lstrip('.')}, {f.stat().st_size} o]")
    return "\n\n".join(parts)


# --- Publication -------------------------------------------------------

def publish(mission):
    """Livrables validés → output/ : le livrable final (livrable.md) et les fichiers des sous-tâches validées."""
    out = artifacts.area(mission.pk, "output")
    if mission.result:
        (out / "livrable.md").write_text(mission.result, encoding="utf-8")
    for st in mission.subtasks.filter(status="done"):
        src = artifacts.mission_dir(mission.pk) / "work" / st.ref
        if src.is_dir():
            shutil.copytree(src, out / st.ref, dirs_exist_ok=True)
    return out


def zip_area(mission_id, area="output"):
    """Archive zip d'une zone de la mission, en mémoire (livrables : quelques Mo)."""
    base = artifacts.area(mission_id, area, create=False)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if base.is_dir():
            for f in sorted(base.rglob("*")):
                if f.is_file() and not f.is_symlink():
                    z.write(f, f.relative_to(base))
    buf.seek(0)
    return buf


def dumps_files(files):
    return json.dumps([str(f) for f in files], ensure_ascii=False)
