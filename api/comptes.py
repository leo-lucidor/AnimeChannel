"""Création des comptes et vérification des mots de passe."""
import hmac

from werkzeug.security import check_password_hash, generate_password_hash

from .modeles import Utilisateur, creer_profil, db


def creer_utilisateur(nom, email, mot_de_passe):
    utilisateur = Utilisateur(nom=nom, prenom="", email=email.strip().lower(),
                              motDePasse=generate_password_hash(mot_de_passe))
    db.session.add(utilisateur)
    db.session.flush()
    creer_profil(utilisateur, nom)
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
