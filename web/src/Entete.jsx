import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router";

import { Pastille } from "./composants.jsx";
import { useSite } from "./contexte.js";

export const LOGO = `${import.meta.env.BASE_URL}img/logo.png`;

export default function Entete() {
    const { profil } = useSite();
    const { pathname } = useLocation();
    const [params] = useSearchParams();
    const naviguer = useNavigate();
    const accueil = pathname === "/";
    const q = (accueil && params.get("q")) || "";
    const [saisie, setSaisie] = useState(q);
    const champ = useRef(null);

    // Suit l'adresse (retour, logo...), sauf pendant la frappe où elle a un temps de retard.
    useEffect(() => {
        if (document.activeElement !== champ.current) setSaisie(q);
    }, [q]);

    // La recherche filtre pendant la frappe ; une seule entrée dans l'historique du navigateur.
    const chercher = (texte) => {
        setSaisie(texte);
        naviguer(texte ? `/?${new URLSearchParams({ q: texte })}` : "/", { replace: accueil });
    };

    return (
        <header className="entete">
            <Link className="logo" to="/"><img src={LOGO} alt="Anime Channel, accueil" width="142" height="40" /></Link>
            <form className="recherche" role="search" onSubmit={(e) => { e.preventDefault(); document.activeElement.blur(); }}>
                <input type="search" placeholder="Rechercher un anime" aria-label="Rechercher un anime"
                    ref={champ} value={saisie} onChange={(e) => chercher(e.target.value)} />
            </form>
            <nav>
                <Link to="/?liste=1">Ma liste</Link>
                <Link to="/ajouter">Ajouter</Link>
                <Link to="/stats">Stats</Link>
                <Link className="profil-actif" to="/profils" title="Changer de profil">
                    <Pastille profil={profil} /><span className="profil-nom">{profil.nom}</span>
                </Link>
            </nav>
        </header>
    );
}
