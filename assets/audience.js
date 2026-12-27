// Mesure d'audience, sans cookie. Le domaine est donné par la balise <script> de chaque page (voir audience.py).
import { init } from "./plausible.js";

const REFUS = "plausible_ignore"; // nom imposé par Plausible, qui n'envoie rien tant que la valeur est « true »
const refuse = () => { try { return localStorage.getItem(REFUS) === "true"; } catch { return false; } };

// Seul le strict nécessaire part : l'adresse de la page sans ses paramètres (sauf ceux des campagnes, utm_…),
// et le seul nom du site de provenance.
function alleger(envoi) {
  const page = new URL(envoi.u);
  for (const cle of [...page.searchParams.keys()]) if (!cle.startsWith("utm_")) page.searchParams.delete(cle);
  page.hash = "";
  envoi.u = page.href;
  if (envoi.r) { try { envoi.r = new URL(envoi.r).origin + "/"; } catch { envoi.r = null; } }
  return envoi;
}

init({
  domain: document.querySelector("script[data-audience]").dataset.audience,
  outboundLinks: true, // clics vers les sources, musées et expositions
  transformRequest: alleger,
  logging: false,
});

// Droit d'opposition : bouton de la page « À propos ».
const bouton = document.getElementById("audience-choix");
if (bouton) {
  const etat = document.getElementById("audience-etat");
  const afficher = () => {
    bouton.textContent = refuse() ? "Accepter de nouveau la mesure" : "Refuser la mesure d'audience";
    etat.textContent = refuse() ? "Vos visites ne sont pas comptées sur ce navigateur." : "Vos visites sont comptées, de façon anonyme.";
  };
  bouton.addEventListener("click", () => {
    try {
      if (refuse()) localStorage.removeItem(REFUS); else localStorage.setItem(REFUS, "true");
      afficher();
    } catch { etat.textContent = "Votre navigateur empêche d'enregistrer ce choix."; }
  });
  afficher();
  bouton.hidden = false;
}
