"""Espace de fichiers d'une mission : ARTIFACTS_DIR/<client>/<mission_id>/{input,work,output}/.

Le client est celui de la mission (« default » s'il n'en a pas). Tout chemin est vérifié : rien ne sort
du dossier de la mission.
"""
from pathlib import Path

from django.conf import settings

AREAS = ("input", "work", "output")
DEFAULT_CLIENT = "default"


class UnsafePath(ValueError):
    pass


def client_slug(mission_id):
    from .models import Mission

    slug = Mission.objects.filter(pk=mission_id).values_list("client__slug", flat=True).first()
    return slug or DEFAULT_CLIENT


def mission_dir(mission_id, client=None):
    return Path(settings.ARTIFACTS_DIR) / (client or client_slug(mission_id)) / str(int(mission_id))


def area(mission_id, name, create=True):
    if name not in AREAS:
        raise UnsafePath(f"Zone inconnue : {name}")
    p = mission_dir(mission_id) / name
    if create:
        p.mkdir(parents=True, exist_ok=True)
    return p


def safe_path(mission_id, relative):
    """Chemin absolu d'un fichier de la mission ; refuse toute sortie du dossier (.., liens, chemins absolus)."""
    base = mission_dir(mission_id).resolve()
    rel = Path(str(relative))
    if rel.is_absolute() or not rel.parts or rel.parts[0] not in AREAS:
        raise UnsafePath(f"Chemin refusé : {relative}")
    target = (base / rel).resolve()
    if not target.is_relative_to(base):
        raise UnsafePath(f"Chemin refusé : {relative}")
    return target


def unique_name(directory, filename):
    """Nom de fichier sans chemin, sans écraser un fichier existant."""
    name = Path(str(filename)).name or "fichier"
    stem, suffix = Path(name).stem, Path(name).suffix
    candidate, i = directory / name, 1
    while candidate.exists():
        candidate = directory / f"{stem}-{i}{suffix}"
        i += 1
    return candidate


def list_files(mission_id):
    base = mission_dir(mission_id)
    out = []
    if not base.is_dir():
        return out
    for name in AREAS:
        d = base / name
        if not d.is_dir():
            continue
        for f in sorted(d.rglob("*")):
            if f.is_file() and not f.is_symlink():
                st = f.stat()
                out.append({"path": str(f.relative_to(base)), "area": name, "size": st.st_size, "modified": st.st_mtime})
    return out
