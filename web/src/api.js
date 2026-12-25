import { useCallback, useEffect, useRef, useState } from "react";

let jeton = "";

export class ErreurApi extends Error {
    constructor(message, code) {
        super(message);
        this.code = code;
    }
}

export async function lireSession() {
    const session = await appeler("GET", "/session");
    jeton = session.jeton;
    return session;
}

/** Appelle l'API du site ; renvoie le JSON ou lève une ErreurApi avec un message affichable. */
export async function appeler(methode, chemin, corps, { signal, keepalive } = {}, dejaRelance = false) {
    let reponse;
    try {
        reponse = await fetch(`/api${chemin}`, {
            method: methode,
            headers: { "Content-Type": "application/json", "X-CSRFToken": jeton },
            body: methode === "GET" ? undefined : JSON.stringify(corps ?? {}),
            signal,
            keepalive,
        });
    } catch (erreur) {
        if (erreur.name === "AbortError") throw erreur;
        throw new ErreurApi("Le site ne répond pas. Vérifiez que l'ordinateur qui l'héberge est allumé.", 0);
    }
    const donnees = await reponse.json().catch(() => ({}));
    if (reponse.ok) return donnees;
    // Jeton périmé (page restée ouverte longtemps, session changée ailleurs) : on en prend un neuf.
    if (donnees.code === "csrf" && !dejaRelance) {
        await lireSession();
        return appeler(methode, chemin, corps, { signal, keepalive }, true);
    }
    // Déconnecté, ou plus de profil choisi : App affiche le bon écran.
    if (reponse.status === 401 || reponse.status === 409) window.dispatchEvent(new Event("session-perdue"));
    throw new ErreurApi(donnees.erreur || "Une erreur est survenue.", reponse.status);
}

/**
 * Charge des données et les recharge à la demande. Pendant un changement d'adresse, les anciennes
 * restent affichées : le lecteur garde ainsi le plein écran d'un épisode à l'autre.
 */
export function useDonnees(chemin) {
    const [etat, setEtat] = useState({ chemin, donnees: null, erreur: null });
    const enCours = useRef(null);
    const recharger = useCallback(async () => {
        enCours.current?.abort();
        const controle = new AbortController();
        enCours.current = controle;
        try {
            const donnees = await appeler("GET", chemin, undefined, { signal: controle.signal });
            if (!controle.signal.aborted) setEtat({ chemin, donnees, erreur: null });
        } catch (erreur) {
            // Un rechargement raté garde ce qui est affiché : une coupure n'interrompt pas la lecture.
            if (!controle.signal.aborted) setEtat((avant) => ({ chemin, donnees: avant.chemin === chemin ? avant.donnees : null, erreur }));
        }
    }, [chemin]);
    useEffect(() => {
        recharger();
        return () => enCours.current?.abort();
    }, [recharger]);
    return { donnees: etat.donnees, erreur: etat.erreur, recharger };
}
