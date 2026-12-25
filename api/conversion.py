"""Conversion des vidéos que les navigateurs ne lisent pas (MKV, HEVC, AC-3...) avec ffmpeg."""
import atexit
import contextlib
import hashlib
import json
import queue
import re
import shutil
import subprocess
import threading
from functools import lru_cache
from pathlib import Path

CONTENEURS = {".mp4", ".m4v", ".mov", ".webm"}
VIDEO_OK = {"h264", "vp8", "vp9", "av1"}
AUDIO_OK = {"aac", "mp3", "opus", "vorbis", "flac"}
SOUS_TITRES_TEXTE = {"ass", "ssa", "subrip", "srt", "webvtt", "mov_text", "text"}
OPENING = re.compile(r"(op|opening|intro|g[ée]n[ée]rique( de d[ée]but)?)\b(?! ?(fin|end))|op ?\d", re.I)


def disponible():
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


@lru_cache(maxsize=2000)
def _sonder(chemin, taille, date):  # taille et date invalident le cache si le fichier change
    try:
        sortie = subprocess.run(
            ["ffprobe", "-v", "error", "-of", "json", "-show_streams", "-show_format",
             "-show_chapters", "-i", chemin],
            capture_output=True, timeout=30, check=True, stdin=subprocess.DEVNULL).stdout
        return json.loads(sortie)
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}


def sonder(chemin):
    if not disponible():
        return {}
    infos = Path(chemin).stat()
    return _sonder(str(chemin), infos.st_size, infos.st_mtime_ns)


def _choisir(infos):
    """Pistes retenues : (vidéo, audio, sous-titres), chacune pouvant être None."""
    flux = infos.get("streams", [])

    def defaut(f):
        return f.get("disposition", {}).get("default", 0)

    def langue(f):
        return (f.get("tags") or {}).get("language", "").lower()

    videos = [f for f in flux if f.get("codec_type") == "video"
              and not f.get("disposition", {}).get("attached_pic")]
    audios = sorted((f for f in flux if f.get("codec_type") == "audio"), key=lambda f: -defaut(f))
    textes = [f for f in flux if f.get("codec_type") == "subtitle"
              and f.get("codec_name") in SOUS_TITRES_TEXTE]
    # Le français d'abord ; les pistes « forcées » ne couvrent que quelques répliques.
    textes.sort(key=lambda f: (langue(f) not in ("fre", "fra", "fr"),
                               f.get("disposition", {}).get("forced", 0), -defaut(f)))
    return (videos or [None])[0], (audios or [None])[0], (textes or [None])[0]


def _video_lisible(piste):
    return piste["codec_name"] in VIDEO_OK and (
        piste["codec_name"] != "h264" or piste.get("pix_fmt") in ("yuv420p", "yuvj420p"))


def lisible(chemin):
    """Vrai si un navigateur courant lit ce fichier tel quel (ou si on n'en sait rien)."""
    infos = sonder(chemin)
    video, audio, _ = _choisir(infos)
    if not video:
        return True  # ffmpeg absent ou fichier abîmé : on laisse le navigateur essayer
    return (Path(chemin).suffix.lower() in CONTENEURS and _video_lisible(video)
            and (not audio or audio["codec_name"] in AUDIO_OK))


def opening(chemin):
    """(début, fin) de l'opening d'après les chapitres du fichier, ou None."""
    for chapitre in sonder(chemin).get("chapters", []):
        titre = (chapitre.get("tags") or {}).get("title", "").strip()
        debut, fin = float(chapitre["start_time"]), float(chapitre["end_time"])
        if OPENING.match(titre) and 20 <= fin - debut <= 180:
            return round(debut), round(fin)
    return None


class Convertisseur:
    """Deux files : l'épisode demandé n'attend pas derrière ceux préparés d'avance."""

    def __init__(self, dossier, taille_max_go):
        self.dossier = Path(dossier)
        self.taille_max = taille_max_go * 1024 ** 3
        self.etats = {}
        self.verrou = threading.Lock()
        self.files = {"demande": queue.Queue(), "avance": queue.Queue()}
        self.processus = set()
        self.demarre = False
        atexit.register(self.arreter)

    # --- Fichiers ---

    def _cle(self, chemin):
        infos = Path(chemin).stat()
        return hashlib.sha256(f"{chemin}|{infos.st_size}|{infos.st_mtime_ns}".encode()).hexdigest()[:24]

    def resultat(self, chemin):
        """La version convertie, si elle existe."""
        fichier = self.dossier / f"{self._cle(chemin)}.mp4"
        return fichier if fichier.is_file() else None

    def sous_titres(self, chemin):
        fichier = self.dossier / f"{self._cle(chemin)}.vtt"
        return fichier if fichier.is_file() else None

    # --- Suivi ---

    def etat(self, chemin):
        if self.resultat(chemin):
            return {"etat": "pret", "pourcent": 100}
        with self.verrou:
            return dict(self.etats.get(self._cle(chemin), {"etat": "absent", "pourcent": 0}))

    def demander(self, chemin, avance=False, tout_reencoder=False):
        """Met la vidéo en file si besoin et renvoie son état."""
        if self.resultat(chemin):
            return self.etat(chemin)
        cle = self._cle(chemin)
        with self.verrou:
            if not self.demarre:
                self._demarrer()
            actuel = self.etats.get(cle)
            en_attente = actuel and actuel["etat"] == "attente"
            if not actuel or actuel["etat"] == "echec" or (en_attente and actuel["avance"] and not avance):
                self.etats[cle] = {"etat": "attente", "pourcent": 0, "avance": avance}
                self.files["avance" if avance else "demande"].put((cle, str(chemin), tout_reencoder))
        return self.etat(chemin)

    def _demarrer(self):
        self.demarre = True
        self.dossier.mkdir(parents=True, exist_ok=True)
        for reste in self.dossier.glob("*.partiel.*"):  # conversions interrompues
            with contextlib.suppress(OSError):
                reste.unlink()
        for file in self.files.values():
            threading.Thread(target=self._travailler, args=(file,), daemon=True).start()

    def _travailler(self, file):
        while True:
            cle, chemin, tout_reencoder = file.get()
            with self.verrou:
                if self.etats[cle]["etat"] != "attente":
                    continue  # déjà prise par l'autre file
                self.etats[cle]["etat"] = "cours"
            try:
                erreur = self._convertir(cle, chemin, tout_reencoder)
            except Exception as exc:
                erreur = str(exc)
            with self.verrou:
                if erreur:
                    self.etats[cle] = {"etat": "echec", "pourcent": 0, "erreur": erreur[-300:]}
                else:
                    self.etats.pop(cle, None)

    # --- ffmpeg ---

    def _commande(self, infos, chemin, sortie, vtt, tout_reencoder):
        video, audio, texte = _choisir(infos)
        if not video:
            return None
        commande = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-progress", "pipe:1", "-i", chemin,
                    "-map", f"0:{video['index']}"]
        if audio:
            commande += ["-map", f"0:{audio['index']}"]
        if _video_lisible(video) and video["codec_name"] != "vp8" and not tout_reencoder:
            commande += ["-c:v", "copy"]
        else:
            commande += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                         "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"]
        if audio and audio["codec_name"] in ("aac", "mp3") and not tout_reencoder:
            commande += ["-c:a", "copy"]
        else:
            commande += ["-c:a", "aac", "-b:a", "192k", "-ac", "2"]
        commande += ["-map_chapters", "-1", "-movflags", "+faststart", str(sortie)]
        if texte:
            commande += ["-map", f"0:{texte['index']}", "-c:s", "webvtt", str(vtt)]
        return commande

    def _convertir(self, cle, chemin, tout_reencoder):
        """Renvoie None si tout va bien, sinon le message d'erreur."""
        infos = sonder(chemin)
        sortie, vtt = self.dossier / f"{cle}.partiel.mp4", self.dossier / f"{cle}.partiel.vtt"
        commande = self._commande(infos, chemin, sortie, vtt, tout_reencoder)
        if not commande:
            return "Aucune piste vidéo reconnue dans ce fichier."
        duree = float(infos.get("format", {}).get("duration") or 0)
        journal = self.dossier / f"{cle}.partiel.log"
        with open(journal, "wb") as erreurs:
            processus = subprocess.Popen(commande, stdout=subprocess.PIPE, stderr=erreurs, text=True)
            self.processus.add(processus)
            for ligne in processus.stdout:
                nom, _, valeur = ligne.strip().partition("=")
                if nom == "out_time_us" and valeur.isdigit() and duree:
                    with self.verrou:
                        self.etats[cle]["pourcent"] = min(99, int(int(valeur) / duree / 10000))
            code = processus.wait()
            self.processus.discard(processus)
        message = journal.read_text(errors="replace").strip()
        journal.unlink()
        if code:
            for reste in (sortie, vtt):
                reste.unlink(missing_ok=True)
            return message or f"ffmpeg a échoué (code {code})."
        # Les sous-titres d'abord : la présence du .mp4 signale que tout est prêt.
        if vtt.exists():
            vtt.replace(self.dossier / f"{cle}.vtt")
        sortie.replace(self.dossier / f"{cle}.mp4")
        self._faire_de_la_place(cle)
        return None

    def _faire_de_la_place(self, garder):
        fichiers = sorted(((f, f.stat()) for f in self.dossier.glob("*.mp4") if ".partiel" not in f.name),
                          key=lambda f: f[1].st_mtime)
        total = sum(infos.st_size for _, infos in fichiers)
        for fichier, infos in fichiers:
            if total <= self.taille_max:
                break
            if fichier.stem == garder:
                continue
            with contextlib.suppress(OSError):  # Windows refuse d'effacer un fichier en lecture
                fichier.unlink()
                fichier.with_suffix(".vtt").unlink(missing_ok=True)
                total -= infos.st_size

    def arreter(self):
        for processus in list(self.processus):
            processus.terminate()
