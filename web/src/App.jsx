import { useCallback, useEffect, useMemo, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigationType } from "react-router";

import { lireSession } from "./api.js";
import { Chargement, Introuvable } from "./composants.jsx";
import { Contexte } from "./contexte.js";
import Entete from "./Entete.jsx";
import Accueil from "./pages/Accueil.jsx";
import Anilist from "./pages/Anilist.jsx";
import Connexion from "./pages/Connexion.jsx";
import Fiche from "./pages/Fiche.jsx";
import { Ajouter, Modifier } from "./pages/Gestion.jsx";
import Profils from "./pages/Profils.jsx";
import Regarder from "./pages/Regarder.jsx";
import Stats from "./pages/Stats.jsx";

export default function App() {
    const [session, setSession] = useState(null);
    const [erreur, setErreur] = useState(null);
    const [message, setMessage] = useState(null);
    const { pathname } = useLocation();
    const navigation = useNavigationType();

    const rafraichir = useCallback(async () => {
        try {
            setSession(await lireSession());
            setErreur(null);
        } catch (e) {
            setErreur(e);
        }
    }, []);

    useEffect(() => {
        rafraichir();
        window.addEventListener("session-perdue", rafraichir);
        return () => window.removeEventListener("session-perdue", rafraichir);
    }, [rafraichir]);

    useEffect(() => {
        if (navigation !== "POP") window.scrollTo(0, 0);
    }, [pathname, navigation]);

    useEffect(() => {
        if (!message) return undefined;
        const minuteur = setTimeout(() => setMessage(null), 8000);
        return () => clearTimeout(minuteur);
    }, [message]);

    const site = useMemo(
        () => ({ profil: session?.profil, profils: session?.profils, rafraichir, annoncer: setMessage }),
        [session, rafraichir],
    );

    if (!session) return <main><Chargement erreur={erreur} recharger={rafraichir} /></main>;
    if (!session.connecte) return <main><Connexion installation={session.installation} apres={rafraichir} /></main>;

    return (
        <Contexte value={site}>
            {session.profil && <Entete />}
            <main>
                {message && <p className="message" role="status">{message}</p>}
                {session.profil ? (
                    // Changer de profil recrée les pages : rien ne reste du profil précédent.
                    <Routes key={session.profil.id}>
                        <Route path="/" element={<Accueil />} />
                        <Route path="/anime/:id" element={<Fiche />} />
                        <Route path="/anime/:id/modifier" element={<Modifier />} />
                        <Route path="/anime/:id/infos" element={<Anilist />} />
                        <Route path="/regarder/:id" element={<Regarder />} />
                        <Route path="/ajouter" element={<Ajouter />} />
                        <Route path="/stats" element={<Stats />} />
                        <Route path="/profils" element={<Profils />} />
                        <Route path="/connexion" element={<Navigate to="/" replace />} />
                        <Route path="/installation" element={<Navigate to="/" replace />} />
                        <Route path="*" element={<Introuvable />} />
                    </Routes>
                ) : (
                    <Profils />
                )}
            </main>
        </Contexte>
    );
}
