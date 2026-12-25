import hmac
import os
import secrets
from pathlib import Path

import click
from dotenv import load_dotenv
from flask import (Flask, Response, abort, flash, g, redirect, render_template, request,
                   send_from_directory, session, url_for)
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import safe_join

from .bibliotheque import (LOCAL, en_vtt, fichier_sous_titres, lecteur, lien_http, scanner)
from .modeles import (Anime, CategorieAnime, Episode, MaListe, Progression, Utilisateur,
                      categorie_par_defaut, db, preparer_base)

RACINE = Path(__file__).resolve().parent.parent
SEUIL_VU = 0.92  # au-delà, il ne reste que le générique
ROUTES_PUBLIQUES = {"connexion", "installation", "static"}


def cle_secrete(dossier):
    fichier = dossier / "secret_key"
    if not fichier.exists():
        fichier.write_text(secrets.token_hex(32))
        fichier.chmod(0o600)
    return fichier.read_text().strip()


def creer_utilisateur(nom, email, mot_de_passe):
    utilisateur = Utilisateur(nom=nom, prenom="", email=email.strip().lower(),
                              motDePasse=generate_password_hash(mot_de_passe))
    db.session.add(utilisateur)
    db.session.commit()
    return utilisateur


def verifier_mot_de_passe(utilisateur, saisi):
    enregistre = utilisateur.motDePasse
    if enregistre.startswith(("scrypt:", "pbkdf2:")):
        return check_password_hash(enregistre, saisi)
    # Ancienne base : mot de passe en clair, chiffré dès la première connexion.
    if hmac.compare_digest(enregistre.encode(), saisi.encode()):
        utilisateur.motDePasse = generate_password_hash(saisi)
        db.session.commit()
        return True
    return False


def create_app(config=None):
    load_dotenv(RACINE / ".env")
    app = Flask(__name__, instance_path=str(RACINE / "instance"))
    app.config.update(
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL"),
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        ANIMES_DIR=os.environ.get("ANIMES_DIR") or str(RACINE / "animes"),
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 30,
        WTF_CSRF_TIME_LIMIT=None,  # une page de lecture peut rester ouverte longtemps
    )
    app.config.update(config or {})
    if not app.config["SQLALCHEMY_DATABASE_URI"] or not app.config["SECRET_KEY"]:
        Path(app.instance_path).mkdir(exist_ok=True)
    if not app.config["SQLALCHEMY_DATABASE_URI"]:
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + str(Path(app.instance_path) / "anime.db")
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = cle_secrete(Path(app.instance_path))
    app.config["ANIMES_DIR"] = str(Path(app.config["ANIMES_DIR"]).expanduser().resolve())

    db.init_app(app)
    CSRFProtect(app)
    with app.app_context():
        preparer_base()
    definir_routes(app)

    @app.cli.command("creer-compte")
    @click.option("--nom", prompt="Pseudo")
    @click.option("--email", prompt="E-mail")
    @click.password_option("--mot-de-passe", prompt="Mot de passe")
    def creer_compte(nom, email, mot_de_passe):
        """Ajoute un compte (famille, amis...)."""
        if Utilisateur.query.filter_by(email=email.strip().lower()).first():
            raise click.ClickException("Un compte utilise déjà cet e-mail.")
        creer_utilisateur(nom, email, mot_de_passe)
        click.echo("Compte créé.")

    return app


def progressions():
    """Progressions de l'utilisateur, par identifiant d'épisode."""
    lignes = Progression.query.filter_by(idUtilisateur=g.utilisateur.idUtilisateur)
    return {p.idEpisode: p for p in lignes}


def episode_a_lancer(anime, suivi):
    """Le premier épisode après le dernier vu, ou celui resté en cours."""
    touches = [e for e in anime.episodes if e.idEpisode in suivi]
    if not touches:
        return anime.episodes[0] if anime.episodes else None
    dernier = max(touches, key=lambda e: suivi[e.idEpisode].maj)
    if not suivi[dernier.idEpisode].vu:
        return dernier
    reste = anime.episodes[anime.episodes.index(dernier) + 1:]
    return next((e for e in reste if e.idEpisode not in suivi or not suivi[e.idEpisode].vu), None)


def definir_routes(app):

    def chemin_local(episode):
        """Chemin de la vidéo sur le disque, ou None."""
        genre, relatif = lecteur(episode.lienEpisode)
        chemin = safe_join(app.config["ANIMES_DIR"], relatif) if genre == "local" else None
        return Path(chemin) if chemin and os.path.isfile(chemin) else None

    @app.before_request
    def exiger_connexion():
        g.utilisateur = None
        if request.endpoint == "static":
            return None
        if session.get("uid"):
            g.utilisateur = db.session.get(Utilisateur, session["uid"])
        if g.utilisateur or request.endpoint in ROUTES_PUBLIQUES:
            return None
        if request.method != "GET":
            abort(401)
        return redirect(url_for("connexion"))

    @app.context_processor
    def outils():
        def url_affiche(anime):
            if (anime.affiche or "").startswith(LOCAL):
                return url_for("affiche", id=anime.idAnime)
            return anime.affiche if lien_http(anime.affiche) else None
        return {"url_affiche": url_affiche, "utilisateur": g.get("utilisateur")}

    @app.errorhandler(404)
    def introuvable(_):
        return render_template("erreur.html", message="Cette page n'existe pas."), 404

    @app.errorhandler(CSRFError)
    def formulaire_expire(_):
        return render_template("erreur.html", message="Ce formulaire a expiré. "
                               "Revenez en arrière, rechargez la page et recommencez."), 400

    # --- Comptes -------------------------------------------------------------

    @app.route("/connexion", methods=["GET", "POST"])
    def connexion():
        if g.utilisateur:
            return redirect(url_for("home"))
        if not Utilisateur.query.first():
            return redirect(url_for("installation"))
        erreur = None
        if request.method == "POST":
            email = request.form.get("email", "").strip()
            trouve = Utilisateur.query.filter(
                db.func.lower(Utilisateur.email) == email.lower()).first()
            if trouve and verifier_mot_de_passe(trouve, request.form.get("mot_de_passe", "")):
                ouvrir_session(trouve)
                return redirect(url_for("home"))
            erreur = "E-mail ou mot de passe incorrect."
        return render_template("connexion.html", installation=False, erreur=erreur)

    @app.route("/installation", methods=["GET", "POST"])
    def installation():
        """Création du tout premier compte ; fermée ensuite."""
        if Utilisateur.query.first():
            return redirect(url_for("connexion"))
        erreur = None
        if request.method == "POST":
            nom = request.form.get("nom", "").strip()
            email = request.form.get("email", "").strip()
            mot_de_passe = request.form.get("mot_de_passe", "")
            if not nom or "@" not in email:
                erreur = "Indiquez un pseudo et un e-mail valide."
            elif len(mot_de_passe) < 8:
                erreur = "Le mot de passe doit faire au moins 8 caractères."
            else:
                ouvrir_session(creer_utilisateur(nom[:255], email[:255], mot_de_passe))
                return redirect(url_for("home"))
        return render_template("connexion.html", installation=True, erreur=erreur)

    def ouvrir_session(utilisateur):
        session.clear()
        session.permanent = True
        session["uid"] = utilisateur.idUtilisateur

    @app.post("/deconnexion")
    def deconnexion():
        session.clear()
        return redirect(url_for("connexion"))

    # --- Catalogue -----------------------------------------------------------

    @app.get("/")
    def home():
        recherche = request.args.get("q", "").strip()
        categorie = request.args.get("categorie", type=int)
        seulement_liste = request.args.get("liste") == "1"
        suivi = progressions()
        ma_liste = {m.idAnime for m in MaListe.query.filter_by(
            idUtilisateur=g.utilisateur.idUtilisateur)}

        tous = Anime.query.options(db.selectinload(Anime.episodes),
                                   db.joinedload(Anime.categorie)).all()
        tous.sort(key=lambda a: a.nomA.lower())
        animes = [a for a in tous
                  if recherche.lower() in a.nomA.lower()
                  and (not categorie or a.idCategorie == categorie)
                  and (not seulement_liste or a.idAnime in ma_liste)]

        reprendre = []
        filtre = bool(recherche or categorie or seulement_liste)
        if not filtre:
            for anime in tous:
                dates = [suivi[e.idEpisode].maj for e in anime.episodes if e.idEpisode in suivi]
                episode = episode_a_lancer(anime, suivi) if dates else None
                if episode:
                    reprendre.append((max(dates), episode))
            reprendre.sort(key=lambda r: r[0], reverse=True)

        categories = {a.idCategorie: a.categorie.nomC for a in tous}
        return render_template(
            "home.html", animes=animes, total=len(tous), suivi=suivi, filtre=filtre,
            reprendre=[e for _, e in reprendre[:7]], recherche=recherche,
            categories=sorted(categories.items(), key=lambda c: c[1]), categorie=categorie,
            seulement_liste=seulement_liste, dossier=app.config["ANIMES_DIR"])

    @app.get("/anime/<int:id>")
    def anime(id):
        fiche = db.get_or_404(Anime, id)
        suivi = progressions()
        return render_template(
            "anime.html", anime=fiche, suivi=suivi, a_lancer=episode_a_lancer(fiche, suivi),
            commence=any(e.idEpisode in suivi for e in fiche.episodes),
            dans_liste=bool(db.session.get(MaListe, (g.utilisateur.idUtilisateur, id))))

    @app.get("/affiche/<int:id>")
    def affiche(id):
        image = db.get_or_404(Anime, id).affiche or ""
        if not image.startswith(LOCAL):
            abort(404)
        return send_from_directory(app.config["ANIMES_DIR"], image[len(LOCAL):], max_age=3600)

    @app.post("/anime/<int:id>/liste")
    def basculer_liste(id):
        db.get_or_404(Anime, id)
        cle = (g.utilisateur.idUtilisateur, id)
        ligne = db.session.get(MaListe, cle)
        if ligne:
            db.session.delete(ligne)
        else:
            db.session.add(MaListe(idUtilisateur=cle[0], idAnime=id))
        db.session.commit()
        return redirect(url_for("anime", id=id))

    # --- Lecture -------------------------------------------------------------

    @app.get("/regarder/<int:id>")
    def regarder(id):
        episode = db.get_or_404(Episode, id)
        genre, adresse = lecteur(episode.lienEpisode)
        sous_titres = None
        if genre == "local":
            chemin = chemin_local(episode)
            if chemin:
                genre, adresse = "video", url_for("video", id=id)
                if fichier_sous_titres(chemin):
                    sous_titres = url_for("sous_titres", id=id)
            else:
                genre = "introuvable"
        episodes = episode.anime.episodes
        rang = episodes.index(episode)
        suivi = progressions()
        return render_template(
            "regarder.html", episode=episode, anime=episode.anime, genre=genre, adresse=adresse,
            sous_titres=sous_titres, suivi=suivi, progression=suivi.get(id),
            precedent=episodes[rang - 1] if rang else None,
            suivant=episodes[rang + 1] if rang + 1 < len(episodes) else None)

    @app.get("/video/<int:id>")
    def video(id):
        chemin = chemin_local(db.get_or_404(Episode, id))
        if not chemin:
            abort(404)
        # conditional=True (par défaut) gère les requêtes Range : avance rapide sans tout charger
        types = {".mkv": "video/x-matroska", ".m4v": "video/mp4", ".mov": "video/mp4"}
        return send_from_directory(chemin.parent, chemin.name,
                                   mimetype=types.get(chemin.suffix.lower()))

    @app.get("/sous-titres/<int:id>")
    def sous_titres(id):
        chemin = chemin_local(db.get_or_404(Episode, id))
        fichier = fichier_sous_titres(chemin) if chemin else None
        if not fichier:
            abort(404)
        return Response(en_vtt(fichier), mimetype="text/vtt")

    def noter(id):
        cle = (g.utilisateur.idUtilisateur, id)
        ligne = db.session.get(Progression, cle)
        if not ligne:
            ligne = Progression(idUtilisateur=cle[0], idEpisode=id, position=0, duree=0, vu=False)
            db.session.add(ligne)
        return ligne

    @app.post("/progression/<int:id>")
    def progression(id):
        db.get_or_404(Episode, id)
        donnees = request.get_json(silent=True)
        try:
            position, duree = float(donnees["position"]), float(donnees["duree"])
        except (TypeError, KeyError, ValueError):
            abort(400)
        if not 0 <= position <= duree < 1e6:  # refuse aussi NaN et l'infini
            abort(400)
        ligne = noter(id)
        ligne.position, ligne.duree = position, duree
        ligne.vu = duree > 0 and position / duree >= SEUIL_VU
        db.session.commit()
        return {"vu": ligne.vu}

    @app.post("/episode/<int:id>/vu")
    def basculer_vu(id):
        db.get_or_404(Episode, id)
        ligne = noter(id)
        if ligne.vu:
            db.session.delete(ligne)
        else:
            ligne.vu, ligne.position = True, 0
        db.session.commit()
        return redirect(url_for("regarder", id=id))

    # --- Gestion -------------------------------------------------------------

    @app.post("/scanner")
    def lancer_scan():
        dossier = app.config["ANIMES_DIR"]
        if not os.path.isdir(dossier):
            flash(f"Le dossier {dossier} n'existe pas. Créez-le ou changez ANIMES_DIR dans .env.")
            return redirect(url_for("ajouter"))
        bilan = scanner(dossier)
        if bilan["episodes"]:
            message = f"{bilan['episodes']} épisode(s) ajouté(s), dont {bilan['animes']} nouvel(s) anime(s)."
        else:
            message = "Aucune nouvelle vidéo trouvée."
        if bilan["ignores"]:
            message += f" {bilan['ignores']} fichier(s) ignoré(s) : nom trop long."
        flash(message)
        return redirect(url_for("home" if bilan["episodes"] else "ajouter"))

    def formulaire_anime(fiche):
        """Remplit la fiche depuis le formulaire ; renvoie une erreur ou None."""
        nom = request.form.get("nom", "").strip()
        image = request.form.get("affiche", "").strip()
        if not nom:
            return "Le titre est obligatoire."
        if image and not lien_http(image):
            return "L'affiche doit être une adresse commençant par http:// ou https://."
        categorie = db.session.get(CategorieAnime, request.form.get("categorie", 0, type=int))
        fiche.nomA = nom[:255]
        fiche.resumeAnime = request.form.get("resume", "").strip()[:3000]
        fiche.idCategorie = (categorie or categorie_par_defaut()).idCategorie
        if image or not (fiche.affiche or "").startswith(LOCAL):
            fiche.affiche = image[:500] or None
        return None

    def page_formulaire(fiche, erreur=None):
        return render_template(
            "formulaire.html", anime=fiche, erreur=erreur, dossier=app.config["ANIMES_DIR"],
            categories=CategorieAnime.query.order_by(CategorieAnime.nomC).all())

    @app.route("/ajouter", methods=["GET", "POST"])
    def ajouter():
        if request.method == "GET":
            return page_formulaire(None)
        fiche = Anime()
        erreur = formulaire_anime(fiche)
        if erreur:
            return page_formulaire(None, erreur), 400
        db.session.add(fiche)
        db.session.commit()
        return redirect(url_for("anime", id=fiche.idAnime))

    @app.route("/anime/<int:id>/modifier", methods=["GET", "POST"])
    def modifier(id):
        fiche = db.get_or_404(Anime, id)
        if request.method == "GET":
            return page_formulaire(fiche)
        erreur = formulaire_anime(fiche)
        if erreur:
            return page_formulaire(fiche, erreur), 400
        db.session.commit()
        return redirect(url_for("anime", id=id))

    @app.post("/anime/<int:id>/supprimer")
    def supprimer(id):
        fiche = db.get_or_404(Anime, id)
        db.session.delete(fiche)
        db.session.commit()
        flash(f"« {fiche.nomA} » a été retiré du site. Vos fichiers vidéo n'ont pas été touchés.")
        return redirect(url_for("home"))

    @app.post("/anime/<int:id>/episodes")
    def ajouter_episode(id):
        fiche = db.get_or_404(Anime, id)
        lien = request.form.get("lien", "").strip()
        numero = request.form.get("numero", type=int)
        if not lien_http(lien) or len(lien) > 255:
            flash("Le lien doit commencer par http:// ou https:// et faire moins de 255 caractères.")
        elif numero is None or not 0 <= numero < 100000:
            flash("Indiquez un numéro d'épisode valide.")
        elif any(e.numeroEpisode == numero for e in fiche.episodes):
            flash(f"L'épisode {numero} existe déjà.")
        else:
            nom = request.form.get("nom", "").strip() or f"Épisode {numero}"
            fiche.episodes.append(Episode(numeroEpisode=numero, nomE=nom[:255], lienEpisode=lien))
            db.session.commit()
        return redirect(url_for("anime", id=id))

    @app.post("/episode/<int:id>/supprimer")
    def supprimer_episode(id):
        episode = db.get_or_404(Episode, id)
        id_anime = episode.idAnime
        db.session.delete(episode)
        db.session.commit()
        return redirect(url_for("anime", id=id_anime))
