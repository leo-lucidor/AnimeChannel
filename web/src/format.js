export const pluriel = (n, mot) => `${n} ${mot}${n > 1 ? "s" : ""}`;

export const nomSaison = (saison) => (saison ? `Saison ${saison}` : "Hors-série");

/** 95 -> « 1:35 » */
export const temps = (secondes) =>
    secondes == null ? "" : `${Math.floor(secondes / 60)}:${String(Math.floor(secondes % 60)).padStart(2, "0")}`;

/** 125 -> « 2 h 05 » */
export const duree = (minutes) =>
    minutes >= 60 ? `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")}` : `${minutes} min`;

/** « 2026-12-25 » -> « 25/12 » ou « 25/12/2026 », sans passer par les fuseaux horaires */
export const dateFr = (iso, annee = true) => {
    const [a, m, j] = iso.split("-");
    return annee ? `${j}/${m}/${a}` : `${j}/${m}`;
};
