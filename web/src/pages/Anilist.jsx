import { Link, useNavigate, useParams, useSearchParams } from "react-router";

import { appeler, useDonnees } from "../api.js";
import { Erreur, Titre } from "../composants.jsx";
import { useAction } from "../contexte.js";

export default function Anilist() {
    const { id } = useParams();
    const [params, setParams] = useSearchParams();
    const q = params.get("q") || "";
    const { donnees, erreur } = useDonnees(`/animes/${id}/anilist?${new URLSearchParams({ q })}`);
    const action = useAction();
    const naviguer = useNavigate();
    const choisir = (choix) => action.lancer(async () => {
        await appeler("POST", `/animes/${id}/anilist`, { q, choix });
        naviguer(`/anime/${id}`);
    });
    const chercher = (e) => {
        e.preventDefault();
        setParams({ q: new FormData(e.currentTarget).get("q") }, { replace: true });
    };
    return (
        <div className="etroit">
            <Titre>Remplir la fiche</Titre>
            <h1>Remplir la fiche avec AniList</h1>
            <p>Choisissez le bon anime. Son affiche, son résumé (en anglais), ses genres et son année remplaceront ceux de la fiche.</p>
            <form className="recherche-infos" onSubmit={chercher}>
                <input type="search" name="q" key={q || donnees?.titre} defaultValue={q || donnees?.titre} aria-label="Titre à chercher sur AniList" />
                <button className="bouton discret">Chercher</button>
            </form>
            <Erreur>{erreur?.message || action.erreur}</Erreur>
            {!donnees && !erreur && <p role="status">Recherche en cours...</p>}
            {donnees?.resultats.length === 0 && <p>Aucun résultat. Essayez le titre japonais ou anglais.</p>}
            <ul className="resultats">
                {donnees?.resultats.map((r) => (
                    <li key={r.id}>
                        {r.affiche && <img src={r.affiche} alt="" width="70" height="100" loading="lazy" />}
                        <div><strong>{r.titre}</strong><br /><small>{[r.annee, ...r.genres].filter(Boolean).join(", ")}</small></div>
                        <button className="bouton discret" disabled={action.enCours} onClick={() => choisir(r.id)} aria-label={`Choisir ${r.titre}`}>Choisir</button>
                    </li>
                ))}
            </ul>
            <p><Link to={`/anime/${id}`}>Retour à la fiche</Link></p>
        </div>
    );
}
