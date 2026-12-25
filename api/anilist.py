"""Fiches remplies depuis AniList (https://docs.anilist.co), sans compte ni clé."""
import html
import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from difflib import SequenceMatcher

from .modeles import Anime, db

REQUETE = """query ($recherche: String) {
  Page(perPage: 8) {
    media(search: $recherche, type: ANIME) {
      id
      title { romaji english native }
      synonyms
      format
      description(asHtml: false)
      genres
      startDate { year }
      coverImage { extraLarge large }
    }
  }
}"""

GENRES = {"Adventure": "Aventure", "Comedy": "Comédie", "Drama": "Drame", "Fantasy": "Fantastique",
          "Horror": "Horreur", "Mahou Shoujo": "Magical girl", "Music": "Musique",
          "Mystery": "Mystère", "Psychological": "Psychologique", "Sci-Fi": "Science-fiction",
          "Slice of Life": "Tranche de vie", "Supernatural": "Surnaturel"}
RESSEMBLANCE_MIN = 0.88  # « Naruto » et « Boruto » sont à 0,83


class ErreurAniList(Exception):
    pass


def chercher(adresse, recherche):
    """Liste de fiches proposées pour ce titre."""
    corps = json.dumps({"query": REQUETE, "variables": {"recherche": recherche}}).encode()
    requete = urllib.request.Request(adresse, corps, {
        "Content-Type": "application/json", "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (compatible; videotheque-locale)"})
    try:
        with urllib.request.urlopen(requete, timeout=10) as reponse:
            medias = json.load(reponse)["data"]["Page"]["media"]
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise ErreurAniList("AniList reçoit trop de demandes. Réessayez dans une minute.") from exc
        raise ErreurAniList(f"AniList a répondu par une erreur ({exc.code}).") from exc
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ErreurAniList("AniList est injoignable. Vérifiez votre connexion.") from exc
    return [_fiche(m) for m in medias]


def _fiche(media):
    titres = media.get("title") or {}
    noms = [titres.get("romaji"), titres.get("english"), titres.get("native"),
            *(media.get("synonyms") or [])]
    image = media.get("coverImage") or {}
    resume = re.sub(r"<br\s*/?>", "\n", media.get("description") or "")
    resume = html.unescape(re.sub(r"<[^>]+>", "", resume))
    return {
        "id": media["id"],
        "titre": titres.get("romaji") or titres.get("english") or titres.get("native") or "",
        "noms": [n for n in noms if n],
        "resume": re.sub(r"\n{3,}", "\n\n", resume).strip()[:3000],
        "genres": [GENRES.get(g, g) for g in media.get("genres") or []],
        "annee": (media.get("startDate") or {}).get("year"),
        "affiche": image.get("extraLarge") or image.get("large"),
    }


def _simplifier(titre):
    sans_accents = unicodedata.normalize("NFKD", titre)
    return "".join(c for c in sans_accents.lower() if c.isalnum())


def meilleure(fiches, titre):
    """La fiche dont un des noms ressemble vraiment au titre, sinon None."""
    cherche = _simplifier(titre)
    notees = [(max(SequenceMatcher(None, cherche, _simplifier(n)).ratio() for n in f["noms"]), f)
              for f in fiches if f["noms"]]
    if not cherche or not notees:
        return None
    note, fiche = max(notees, key=lambda n: n[0])
    if note >= RESSEMBLANCE_MIN:
        return fiche
    # Titre abrégé : « Frieren » pour « Frieren: Beyond Journey's End », premier résultat seulement
    debut = re.compile(re.escape(titre.strip()) + r"\b", re.I)
    if len(cherche) >= 5 and any(debut.match(n) for n in fiches[0]["noms"]):
        return fiches[0]
    return None


def appliquer(anime, fiche, remplacer=False):
    """Complète la fiche ; ne touche à ce qui est déjà rempli que si `remplacer`."""
    anime.anilist = fiche["id"]
    if fiche["resume"] and (remplacer or not anime.resumeAnime):
        anime.resumeAnime = fiche["resume"]
    if fiche["affiche"] and (remplacer or not anime.affiche):
        anime.affiche = fiche["affiche"][:500]
    if fiche["genres"] and (remplacer or not anime.genres):
        anime.genres = ", ".join(fiche["genres"])[:255]
    if fiche["annee"] and (remplacer or not anime.annee):
        anime.annee = fiche["annee"]


class Remplissage:
    """Complète en arrière-plan les fiches jamais cherchées."""

    def __init__(self, app):
        self.app = app
        self.verrou = threading.Lock()

    def lancer(self):
        if self.app.config["ANILIST_AUTO"]:
            threading.Thread(target=self.passer, daemon=True, name="anilist").start()

    def passer(self):
        if not self.verrou.acquire(blocking=False):
            return  # déjà en cours : la boucle prendra aussi les nouvelles fiches
        try:
            with self.app.app_context():
                while True:
                    anime = Anime.query.filter(Anime.anilist.is_(None)).order_by(Anime.idAnime).first()
                    if not anime:
                        return
                    id_anime, titre = anime.idAnime, anime.nomA
                    db.session.rollback()  # ne garde rien d'ouvert pendant l'appel réseau
                    try:
                        fiche = meilleure(chercher(self.app.config["ANILIST_URL"], titre), titre)
                    except ErreurAniList as exc:
                        self.app.logger.warning("%s Nouvel essai au prochain import.", exc)
                        return
                    anime = db.session.get(Anime, id_anime)
                    if anime and anime.anilist is None:
                        if fiche:
                            appliquer(anime, fiche)
                        else:
                            anime.anilist = 0
                        db.session.commit()
                    time.sleep(self.app.config["ANILIST_PAUSE"])
        except Exception:
            self.app.logger.exception("Remplissage des fiches interrompu")
        finally:
            self.verrou.release()
