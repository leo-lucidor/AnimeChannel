// Lance la conversion de l'épisode, affiche son avancement, puis recharge la page.
const lecteur = document.getElementById("lecteur");

function echecLecture(raison) {
    document.getElementById("conversion").hidden = true;
    document.getElementById("erreur").hidden = false;
    if (raison) document.getElementById("raison").textContent = raison;
}

async function convertir(forcer = false) {
    const adresse = lecteur.dataset.conversion;
    if (!adresse) return echecLecture();
    document.getElementById("conversion").hidden = false;
    let methode = "POST";
    let erreurs = 0;
    for (;;) {
        try {
            const reponse = await fetch(adresse + (forcer && methode === "POST" ? "?forcer=1" : ""), {
                method: methode,
                headers: { "X-CSRFToken": lecteur.dataset.jeton },
            });
            if (!reponse.ok) throw new Error(reponse.status);
            const { etat, pourcent } = await reponse.json();
            if (etat === "pret") return location.reload();
            if (etat === "echec") return echecLecture("La conversion a échoué. Le fichier est peut-être abîmé ou incomplet.");
            // « absent » : le site a redémarré entre-temps, on relance
            methode = etat === "absent" ? "POST" : "GET";
            document.getElementById("avancement").value = pourcent;
            document.getElementById("pourcent").textContent = etat === "cours" ? `${pourcent} %` : "En attente";
            erreurs = 0;
        } catch {
            erreurs += 1;
            if (erreurs > 5) return echecLecture("Le site ne répond plus. Rechargez la page pour réessayer.");
        }
        await new Promise((suite) => setTimeout(suite, 1500));
    }
}
