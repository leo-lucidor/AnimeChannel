"""Import des vidéos du disque et interprétation des liens d'épisodes."""
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .modeles import Anime, Episode, categorie_par_defaut, db

LOCAL = "local:"
VIDEOS = {".mp4", ".m4v", ".webm", ".mkv", ".mov", ".ogv"}
IMAGES = {".jpg", ".jpeg", ".png", ".webp"}
NOMS_AFFICHE = {"affiche", "poster", "cover", "folder"}


# --- Liens -------------------------------------------------------------------

def lien_http(lien):
    url = urlparse(lien or "")
    return url.scheme in ("http", "https") and bool(url.netloc)


def lecteur(lien):
    """Renvoie (type, adresse) : video, iframe ou externe."""
    if lien.startswith(LOCAL):
        return "local", lien[len(LOCAL):]
    if not lien_http(lien):
        return "externe", ""
    url = urlparse(lien)
    hote = (url.hostname or "").removeprefix("www.").removeprefix("m.")
    morceaux = [m for m in url.path.split("/") if m]
    identifiant = None
    if hote == "youtu.be" and morceaux:
        identifiant = morceaux[0]
    elif hote in ("youtube.com", "youtube-nocookie.com"):
        if morceaux[:1] == ["watch"]:
            identifiant = parse_qs(url.query).get("v", [None])[0]
        elif len(morceaux) > 1 and morceaux[0] in ("embed", "shorts", "live"):
            identifiant = morceaux[1]
    if identifiant and re.fullmatch(r"[\w-]+", identifiant):
        return "iframe", f"https://www.youtube-nocookie.com/embed/{identifiant}"
    if hote == "dailymotion.com" and "video" in morceaux[:-1]:
        identifiant = morceaux[morceaux.index("video") + 1].split("_")[0]
        return "iframe", f"https://www.dailymotion.com/embed/video/{identifiant}"
    if hote == "vimeo.com" and morceaux and morceaux[0].isdigit():
        return "iframe", f"https://player.vimeo.com/video/{morceaux[0]}"
    if Path(url.path).suffix.lower() in VIDEOS:
        return "video", lien
    return "externe", lien


# --- Noms de fichiers --------------------------------------------------------

def cle_naturelle(texte):
    return [int(m) if m.isdigit() else m.lower() for m in re.split(r"(\d+)", str(texte))]


def analyser_nom(nom, titre_anime=""):
    """« [Team] Titre - 03 - Le départ [1080p] » -> (3, « Le départ »)."""
    propre = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", nom)
    propre = re.sub(r"[._]+", " ", propre)
    propre = re.sub(r"\b(\d{3,4}p|[xh] ?26[45]|10 ?bits?|hevc|aac|flac|vostfr|vf|multi|bluray|web-?dl)\b",
                    " ", propre, flags=re.I)
    propre = re.sub(r"\s+", " ", propre).strip(" -")
    if titre_anime and propre.lower().startswith(titre_anime.lower()):
        propre = propre[len(titre_anime):].strip(" -")
    motifs = (r"\bS\d{1,2} ?E(\d{1,4})\b",
              r"\b(?:[ée]pisode|ep|e) ?(\d{1,4})\b",
              r"(?:^|- )(\d{1,4})(?:v\d)?(?= |$)",
              r"\b(\d{1,4})(?:v\d)?$")
    for motif in motifs:
        trouve = re.search(motif, propre, flags=re.I)
        if trouve:
            return int(trouve[1]), propre[trouve.end():].strip(" -:")
    return None, propre


# --- Import ------------------------------------------------------------------

def scanner(racine):
    """Ajoute à la base les vidéos rangées dans racine/<Anime>[/<Saison>]/."""
    racine = Path(racine)
    bilan = {"animes": 0, "episodes": 0, "ignores": 0}
    connus = {lien for (lien,) in db.session.query(Episode.lienEpisode)}
    dossiers = [d for d in racine.rglob("*") if d.is_dir()
                and not any(p.startswith(".") for p in d.relative_to(racine).parts)]

    for dossier in sorted(dossiers, key=cle_naturelle):
        fichiers = [f for f in dossier.iterdir() if f.is_file() and not f.name.startswith(".")]
        videos = sorted((f for f in fichiers if f.suffix.lower() in VIDEOS),
                        key=lambda f: cle_naturelle(f.name))
        if not videos:
            continue
        parties = dossier.relative_to(racine).parts
        titre = " – ".join(parties)[:255]
        prefixe = f"{LOCAL}{'/'.join(parties)}/"

        # Un anime renommé sur le site reste relié à son dossier.
        anime = None
        for episode in Episode.query.filter(Episode.lienEpisode.startswith(prefixe, autoescape=True)):
            if "/" not in episode.lienEpisode[len(prefixe):]:
                anime = episode.anime
                break
        anime = anime or Anime.query.filter_by(nomA=titre).first()

        numeros = {e.numeroEpisode for e in anime.episodes} if anime else set()
        for video in videos:
            lien = prefixe + video.name
            if lien in connus:
                continue
            if len(lien) > 255:
                bilan["ignores"] += 1
                continue
            if anime is None:
                anime = Anime(nomA=titre, resumeAnime="", categorie=categorie_par_defaut())
                db.session.add(anime)
                bilan["animes"] += 1
            numero, nom = analyser_nom(video.stem, parties[0])
            if numero is None or numero in numeros:
                numero = max(numeros, default=0) + 1
            numeros.add(numero)
            anime.episodes.append(Episode(numeroEpisode=numero, lienEpisode=lien,
                                          nomE=(nom or f"Épisode {numero}")[:255]))
            connus.add(lien)
            bilan["episodes"] += 1

        if anime and not anime.affiche:
            candidats = fichiers + (list(dossier.parent.iterdir()) if len(parties) > 1 else [])
            for image in candidats:
                if image.stem.lower() in NOMS_AFFICHE and image.suffix.lower() in IMAGES:
                    anime.affiche = LOCAL + image.relative_to(racine).as_posix()
                    break
    db.session.commit()
    return bilan


# --- Sous-titres -------------------------------------------------------------

def fichier_sous_titres(video):
    """Cherche « video.vtt », « video.srt » ou « video.fr.srt » à côté de la vidéo."""
    video = Path(video)
    for suffixe in (".vtt", ".srt", ".fr.vtt", ".fr.srt"):
        candidat = video.with_name(video.stem + suffixe)
        if candidat.is_file():
            return candidat
    return None


def en_vtt(fichier):
    octets = fichier.read_bytes()
    try:
        contenu = octets.decode("utf-8-sig")
    except UnicodeDecodeError:
        contenu = octets.decode("cp1252", errors="replace")
    if contenu.lstrip().startswith("WEBVTT"):
        return contenu
    contenu = contenu.replace("\r\n", "\n")
    return "WEBVTT\n\n" + re.sub(r"(\d\d:\d\d:\d\d),(\d{3})", r"\1.\2", contenu)
