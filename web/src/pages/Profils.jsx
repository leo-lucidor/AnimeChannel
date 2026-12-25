import { useState } from "react";
import { useNavigate } from "react-router";

import { appeler } from "../api.js";
import { Erreur, Pastille, Titre } from "../composants.jsx";
import { useAction, useSite } from "../contexte.js";

export default function Profils() {
    const { profils, rafraichir } = useSite();
    const [gerer, setGerer] = useState(false);
    const { enCours, erreur, lancer } = useAction();
    const naviguer = useNavigate();

    const faire = (methode, chemin, corps) => lancer(async () => {
        await appeler(methode, chemin, corps);
        await rafraichir();
        return true;
    });
    const choisir = async (p) => {
        if (await faire("POST", `/profils/${p.id}/choisir`)) naviguer("/");
    };
    const renommer = (e, p) => {
        e.preventDefault();
        faire("PATCH", `/profils/${p.id}`, { nom: new FormData(e.currentTarget).get("nom") });
    };
    const supprimer = (p) => {
        if (confirm(`Supprimer le profil ${p.nom}, sa progression, sa liste et ses notes ?`)) faire("DELETE", `/profils/${p.id}`);
    };
    const ajouter = async (e) => {
        e.preventDefault();
        const formulaire = e.currentTarget;
        if (await faire("POST", "/profils", { nom: new FormData(formulaire).get("nom") })) formulaire.reset();
    };

    return (
        <div className="profils">
            <Titre>Profils</Titre>
            <h1>{gerer ? "Gérer les profils" : "Qui regarde ?"}</h1>
            <Erreur>{erreur}</Erreur>
            <ul>
                {profils.map((p) => (
                    <li key={p.id}>
                        {gerer ? (
                            <>
                                <Pastille profil={p} grande />
                                <form onSubmit={(e) => renommer(e, p)}>
                                    <input name="nom" defaultValue={p.nom} maxLength="40" required aria-label={`Nom du profil ${p.nom}`} />
                                    <button className="lien" disabled={enCours}>Renommer</button>
                                </form>
                                {profils.length > 1 && (
                                    <button className="lien" disabled={enCours} onClick={() => supprimer(p)} aria-label={`Supprimer le profil ${p.nom}`}>Supprimer</button>
                                )}
                            </>
                        ) : (
                            <button className="choix" disabled={enCours} onClick={() => choisir(p)}><Pastille profil={p} grande />{p.nom}</button>
                        )}
                    </li>
                ))}
            </ul>
            <form className="nouveau" onSubmit={ajouter}>
                <input name="nom" maxLength="40" required placeholder="Nom du nouveau profil" aria-label="Nom du nouveau profil" />
                <button className="bouton discret" disabled={enCours}>Ajouter</button>
            </form>
            <div className="actions centre">
                <button className="lien" onClick={() => setGerer(!gerer)}>{gerer ? "Terminé" : "Gérer les profils"}</button>
                <button className="lien" onClick={async () => { if (await faire("POST", "/deconnexion")) naviguer("/"); }}>Déconnexion</button>
            </div>
        </div>
    );
}
