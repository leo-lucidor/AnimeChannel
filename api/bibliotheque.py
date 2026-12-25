"""Import des vidéos du disque et interprétation des liens d'épisodes."""
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .modeles import Anime, Episode, Favori, FichierRetire, categorie_par_defaut, db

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
    return [(0, int(m), "") if m.isdigit() else (1, 0, m.lower())
            for m in re.split(r"(\d+)", str(texte)) if m]


def saison_du_dossier(nom):
    """Numéro de saison d'un sous-dossier, 0 pour les hors-série, None si ce n'en est pas un."""
    trouve = re.match(r"(?:saison|season|s|cour|partie|part)[ ._-]*(\d{1,2})(?!\d)", nom, re.I)
    if trouve:
        return int(trouve[1])
    if re.match(r"(oav|ova|ona|oad|films?|movies?|sp[ée]cia(l|ux|ls)|hors[ -]s[ée]rie|bonus)\b", nom, re.I):
        return 0
    return None


def analyser_nom(nom, titre_anime=""):
    """« [Team] Titre - S02E03 - Le départ [1080p] » -> (2, 3, « Le départ »)."""
    propre = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", nom)
    propre = re.sub(r"[._]+", " ", propre)
    propre = re.sub(r"\b(\d{3,4}p|[xh] ?26[45]|10 ?bits?|hevc|aac|flac|vostfr|vf|multi|bluray|web-?dl)\b",
                    " ", propre, flags=re.I)
    propre = re.sub(r"\s+", " ", propre).strip(" -")
    if titre_anime and propre.lower().startswith(titre_anime.lower()):
        propre = propre[len(titre_anime):].strip(" -")
    trouve = re.search(r"\bS(\d{1,2}) ?E(\d{1,4})\b", propre, flags=re.I)
    if trouve:
        return int(trouve[1]), int(trouve[2]), propre[trouve.end():].strip(" -:")
    motifs = (r"\b(?:[ée]pisode|ep|e) ?(\d{1,4})\b",
              r"(?:^|- )(\d{1,4})(?:v\d)?(?= |$)",
              r"\b(\d{1,4})(?:v\d)?$")
    for motif in motifs:
        trouve = re.search(motif, propre, flags=re.I)
        if trouve:
            return None, int(trouve[1]), propre[trouve.end():].strip(" -:")
    return None, None, propre


# --- Import ------------------------------------------------------------------

_verrou = threading.Lock()


def lister_videos(racine):
    """{lien: chemin} de toutes les vidéos rangées dans un sous-dossier de racine."""
    racine = Path(racine)
    videos = {}
    for dossier, sous_dossiers, fichiers in os.walk(racine):
        sous_dossiers[:] = [d for d in sous_dossiers if not d.startswith(".")]
        if Path(dossier) == racine:
            continue
        for nom in fichiers:
            if not nom.startswith(".") and Path(nom).suffix.lower() in VIDEOS:
                chemin = Path(dossier, nom)
                videos[LOCAL + chemin.relative_to(racine).as_posix()] = chemin
    return videos


def nouvelles_videos(racine):
    """Vidéos ni connues du site, ni retirées par l'utilisateur."""
    connus = {lien for (lien,) in db.session.query(Episode.lienEpisode)}
    connus |= {lien for (lien,) in db.session.query(FichierRetire.lien)}
    return {lien: chemin for lien, chemin in lister_videos(racine).items() if lien not in connus}


def _emplacement(dossiers):
    """(« Titre », saison ou None, dossiers de l'anime) d'après les dossiers parents."""
    saison = saison_du_dossier(dossiers[-1]) if len(dossiers) > 1 else None
    base = dossiers[:-1] if saison is not None else dossiers
    return " – ".join(base)[:255], saison, base


def _regrouper_saisons(racine):
    """Réunit les fiches « Titre – Saison 2 » créées par la première version de l'import."""
    for fiche in Anime.query.filter(Anime.nomA.contains(" – ")).all():
        liens = [e.lienEpisode for e in fiche.episodes]
        if not liens or not all(lien.startswith(LOCAL) for lien in liens):
            continue
        dossiers = Path(liens[0][len(LOCAL):]).parts[:-1]
        if len(dossiers) < 2 or fiche.nomA != " – ".join(dossiers)[:255]:
            continue
        titre, saison, _ = _emplacement(dossiers)
        if saison is None:
            continue
        cible = Anime.query.filter_by(nomA=titre).first()
        if cible is None:
            fiche.nomA = titre
            for episode in fiche.episodes:
                episode.saison = saison
            db.session.flush()
            continue
        pris = {(e.saison, e.numeroEpisode) for e in cible.episodes}
        if any((saison, e.numeroEpisode) in pris for e in fiche.episodes):
            continue
        profils = {f.idProfil for f in cible.favoris}
        for favori in fiche.favoris:
            if favori.idProfil not in profils:
                cible.favoris.append(Favori(idProfil=favori.idProfil))
        cible.affiche = cible.affiche or fiche.affiche
        cible.resumeAnime = cible.resumeAnime or fiche.resumeAnime
        for episode in list(fiche.episodes):
            episode.saison = saison
            episode.anime = cible
        db.session.flush()
        db.session.expire(fiche)
        db.session.delete(fiche)
        db.session.flush()


def scanner(racine, videos=None, reprendre_retires=False):
    """Ajoute les vidéos de racine/<Anime>[/<Saison>]/ ; limité à `videos` si fourni."""
    with _verrou:
        try:
            return _scanner(Path(racine), videos, reprendre_retires)
        except Exception:
            db.session.rollback()
            raise


def _scanner(racine, videos, reprendre_retires):
    bilan = {"animes": 0, "episodes": 0, "ignores": 0}
    _regrouper_saisons(racine)
    if reprendre_retires:
        FichierRetire.query.delete()
    nouvelles = nouvelles_videos(racine)
    if videos is not None:
        nouvelles = {lien: chemin for lien, chemin in nouvelles.items() if lien in videos}

    # Un anime renommé sur le site reste relié à son dossier.
    par_dossier = {}
    for episode in Episode.query.filter(Episode.lienEpisode.startswith(LOCAL)):
        dossiers = Path(episode.lienEpisode[len(LOCAL):]).parts[:-1]
        if dossiers:
            par_dossier.setdefault(_emplacement(dossiers)[2], episode.anime)

    touches = {}
    for lien in sorted(nouvelles, key=cle_naturelle):
        if len(lien) > 255:
            bilan["ignores"] += 1
            continue
        chemin = nouvelles[lien]
        titre, saison_dossier, base = _emplacement(chemin.relative_to(racine).parts[:-1])
        anime = par_dossier.get(base) or Anime.query.filter_by(nomA=titre).first()
        if anime is None:
            anime = Anime(nomA=titre, resumeAnime="", categorie=categorie_par_defaut())
            db.session.add(anime)
            bilan["animes"] += 1
        par_dossier[base] = anime
        touches.setdefault(base, (anime, []))[1].append(chemin.parent)

        saison, numero, nom = analyser_nom(chemin.stem, base[-1])
        saison = saison_dossier if saison_dossier is not None else (1 if saison is None else saison)
        numeros = {e.numeroEpisode for e in anime.episodes if e.saison == saison}
        if numero is None or numero in numeros:
            numero = max(numeros, default=0) + 1
        anime.episodes.append(Episode(saison=saison, numeroEpisode=numero, lienEpisode=lien,
                                      nomE=(nom or f"Épisode {numero}")[:255]))
        db.session.flush()
        bilan["episodes"] += 1

    for base, (anime, dossiers) in touches.items():
        if not anime.affiche:
            image = _chercher_affiche([racine.joinpath(*base), *dossiers])
            if image:
                anime.affiche = LOCAL + image.relative_to(racine).as_posix()
    db.session.commit()
    return bilan


def _chercher_affiche(dossiers):
    for dossier in dict.fromkeys(dossiers):
        for image in sorted(dossier.iterdir()):
            if image.stem.lower() in NOMS_AFFICHE and image.suffix.lower() in IMAGES:
                return image
    return None


def retirer(episodes):
    """Mémorise les fichiers d'épisodes supprimés pour que l'import ne les remette pas."""
    for episode in episodes:
        if episode.lienEpisode.startswith(LOCAL):
            db.session.merge(FichierRetire(lien=episode.lienEpisode))


class Surveillance:
    """Importe tout seul les nouvelles vidéos dès que leur copie est terminée."""

    def __init__(self, app, apres_import):
        self.app = app
        self.apres_import = apres_import
        self.vues = {}

    def demarrer(self):
        threading.Thread(target=self._boucle, daemon=True, name="surveillance").start()

    def _boucle(self):
        while True:
            try:
                self.passer()
            except Exception:
                self.app.logger.exception("Import automatique : nouvel essai au prochain passage")
            time.sleep(self.app.config["INTERVALLE_SURVEILLANCE"])

    def passer(self):
        """Un fichier est importé quand il n'a pas bougé entre deux passages."""
        racine = self.app.config["ANIMES_DIR"]
        if not os.path.isdir(racine):
            return None
        with self.app.app_context():
            etats = {}
            for lien, chemin in nouvelles_videos(racine).items():
                try:
                    infos = chemin.stat()
                except OSError:
                    continue
                if infos.st_size:
                    etats[lien] = (infos.st_size, infos.st_mtime_ns)
            stables = {lien for lien, etat in etats.items() if self.vues.get(lien) == etat}
            self.vues = etats
            if not stables:
                return None
            bilan = scanner(racine, videos=stables)
            if bilan["episodes"]:
                self.app.logger.info("Import automatique : %s épisode(s)", bilan["episodes"])
                self.apres_import()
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
