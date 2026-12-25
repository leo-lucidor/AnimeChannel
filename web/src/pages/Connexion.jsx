import { appeler } from "../api.js";
import { Erreur, Titre } from "../composants.jsx";
import { useAction } from "../contexte.js";
import { LOGO } from "../Entete.jsx";

export default function Connexion({ installation, apres }) {
    const { enCours, erreur, lancer } = useAction();
    const envoyer = (e) => {
        e.preventDefault();
        const donnees = Object.fromEntries(new FormData(e.currentTarget));
        lancer(async () => {
            await appeler("POST", installation ? "/installation" : "/connexion", donnees);
            await apres();
        });
    };
    return (
        <div className="acces">
            <Titre>{installation ? "Créer mon compte" : "Connexion"}</Titre>
            <img src={LOGO} alt="Anime Channel" width="397" height="112" />
            <h1>{installation ? "Créez votre compte" : "Connexion"}</h1>
            {installation && <p>Ce premier compte vous donne accès au site. L'inscription se ferme ensuite.</p>}
            <Erreur>{erreur}</Erreur>
            <form className="champs" onSubmit={envoyer}>
                {installation && <label>Pseudo <input name="nom" required maxLength="255" autoComplete="nickname" /></label>}
                <label>E-mail <input type="email" name="email" required maxLength="255" autoComplete="email" /></label>
                <label>Mot de passe <input type="password" name="motDePasse" required minLength={installation ? 8 : undefined}
                    autoComplete={installation ? "new-password" : "current-password"} /></label>
                <button className="bouton" disabled={enCours}>{installation ? "Créer mon compte" : "Se connecter"}</button>
            </form>
        </div>
    );
}
