import { Component, useState } from "react";
import { Link } from "react-router";

export function Titre({ children }) {
    return <title>{`${children} - Anime Channel`}</title>;
}

export function Affiche({ titre, image }) {
    const [cassee, setCassee] = useState(null);
    return (
        <span className="affiche">
            <span className="affiche-titre" aria-hidden="true">{titre}</span>
            {image && image !== cassee && <img src={image} alt="" loading="lazy" onError={() => setCassee(image)} />}
        </span>
    );
}

export function Barre({ pourcent }) {
    if (!pourcent) return null;
    return (
        <span className="barre" role="img" aria-label={`${pourcent} % regardé`}>
            <span style={{ width: `${pourcent}%` }} />
        </span>
    );
}

export function Pastille({ profil, grande }) {
    return (
        <span className={`pastille c${profil.couleur} ${grande ? "grande" : ""}`} aria-hidden="true">
            {[...profil.nom][0].toUpperCase()}
        </span>
    );
}

export function Erreur({ children }) {
    return children ? <p className="erreur" role="alert">{children}</p> : null;
}

/** Page d'attente ou d'erreur tant que les données ne sont pas là. */
export function Chargement({ erreur, recharger }) {
    if (!erreur) return <p className="chargement" role="status">Chargement...</p>;
    return (
        <div className="vide">
            <Titre>Erreur</Titre>
            <h1>{erreur.code === 404 ? "Cette page n'existe pas" : erreur.message}</h1>
            <div className="actions centre">
                {erreur.code !== 404 && <button className="bouton" onClick={recharger}>Réessayer</button>}
                <Link className="bouton discret" to="/">Retour à l'accueil</Link>
            </div>
        </div>
    );
}

export function Introuvable() {
    return <Chargement erreur={{ code: 404 }} />;
}

export class Garde extends Component {
    state = { plante: false };

    static getDerivedStateFromError() {
        return { plante: true };
    }

    render() {
        if (!this.state.plante) return this.props.children;
        return (
            <main className="vide">
                <h1>Une erreur est survenue</h1>
                <button className="bouton" onClick={() => location.assign("/")}>Recharger le site</button>
            </main>
        );
    }
}
