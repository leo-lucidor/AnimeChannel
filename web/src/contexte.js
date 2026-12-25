import { createContext, useCallback, useContext, useState } from "react";

/** { profil, profils, rafraichir, annoncer } */
export const Contexte = createContext(null);
export const useSite = () => useContext(Contexte);

/** Lance une action de l'API : bloque les doubles clics et garde le message d'erreur. */
export function useAction() {
    const [enCours, setEnCours] = useState(false);
    const [erreur, setErreur] = useState(null);
    const lancer = useCallback(async (action) => {
        setEnCours(true);
        setErreur(null);
        try {
            return await action();
        } catch (e) {
            setErreur(e.message);
            return undefined;
        } finally {
            setEnCours(false);
        }
    }, []);
    return { enCours, erreur, lancer };
}
