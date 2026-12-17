"use strict";
// Scan ta ville : carte d'accueil, lancement des scans, liste des résultats et fiche entreprise.
const $ = id => document.getElementById(id);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const val = v => (v === null || v === undefined || v === "") ? '<span class="na">non disponible</span>' : esc(v);
const safeUrl = u => /^https?:\/\//i.test(u || "") ? u : null;
const fdate = iso => { try { return new Date(iso).toLocaleDateString("fr-FR",{day:"numeric",month:"long",year:"numeric"}); } catch(e){ return ""; } };
const api = async (url, opt = {}) => {
  const r = await fetch(url, Object.assign({headers: {"Content-Type": "application/json"}}, opt));
  if (!r.ok) { let m = r.statusText; try { m = (await r.json()).detail || m; } catch(e){} throw new Error(typeof m === "string" ? m : JSON.stringify(m)); }
  return r.json();
};
// Mémoire de l'écran (vue de la carte, dernier scan ouvert, réglages du formulaire) : conservée dans ce navigateur
const MEM = "scantaville.ecran";
const lireMem = () => { try { return JSON.parse(localStorage.getItem(MEM)) || {}; } catch (e) { return {}; } };
const ecrireMem = patch => { try { localStorage.setItem(MEM, JSON.stringify(Object.assign(lireMem(), patch))); } catch (e) {} };
const COUL = {sans: "#0A6EBD", faible: "#0A6EBD", moyen: "#38BDF8", ok: "#0B1B33", gris: "#AFC2D6"};
const LIB_MODE = {sans_site: "Entreprises sans site", seo_faible: "Sites au SEO faible"};

let cfg = null, mode = "sans_site", centre = null, lieu = null, scanId = null, resultats = [], vue = "retenues", courant = null, poll = null;

// ------------------------------------------------------------------ carte
const map = L.map("map", {zoomControl: false}).setView([43.62, 7.1], 11);
L.control.zoom({position: "topright", zoomInTitle: "Zoomer", zoomOutTitle: "Dézoomer"}).addTo(map);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom: 19, attribution: "© contributeurs OpenStreetMap"}).addTo(map);
const zone = L.circle([0, 0], {radius: 500, color: "#0A6EBD", weight: 2, fillColor: "#38BDF8", fillOpacity: .1, dashArray: "8 6", className: "zone-radar"});
const centreMk = L.circleMarker([0, 0], {radius: 6, color: "#fff", fillColor: "#0A6EBD", fillOpacity: 1, weight: 3});
// Anneaux intérieurs de la zone (effet radar), recalés à chaque changement de la zone
const anneaux = [.66, .33].map(k => ({k, c: L.circle([0, 0], {radius: 1, interactive: false, color: "#7CC6F3", weight: 1, fill: false, dashArray: "2 5"})}));
function syncZone() {
  const on = map.hasLayer(zone), ll = zone.getLatLng(), r = zone.getRadius();
  anneaux.forEach(a => { a.c.setLatLng(ll).setRadius(r * a.k); if (on) a.c.addTo(map); });
  majChip();
}
function majChip() {
  $("zchip").hidden = !centre;
  $("zchip-r").textContent = $("rayon-v").textContent;
  $("zchip-m").textContent = LIB_MODE[scanId && scanCourant ? scanCourant.mode : mode] || "";
}
const couche = L.layerGroup().addTo(map);
map.on("moveend", () => { const c = map.getCenter(); ecrireMem({vue: [c.lat, c.lng, map.getZoom()]}); });
// Un clic sur la carte place la zone, sauf quand un scan est affiché (« Nouveau scan » libère la carte)
map.on("click", e => { if (!scanId) placer(e.latlng.lat, e.latlng.lng, null); });

function placer(lat, lon, nom, zoom) {
  if (scanId) $("nouveau").click();
  centre = {lat, lon}; lieu = nom;
  zone.setLatLng([lat, lon]).setRadius(+$("rayon").value).addTo(map);
  centreMk.setLatLng([lat, lon]).addTo(map);
  syncZone();
  if (zoom) map.fitBounds(zone.getBounds(), {paddingTopLeft: [30, 130], paddingBottomRight: [30, 30]});
  ecrireMem({centre: {lat, lon, nom}});
  $("centre-hint").textContent = nom ? `Zone centrée sur ${nom}. Clique ailleurs sur la carte pour la déplacer.` : `Zone centrée sur le point choisi (${lat.toFixed(4)}, ${lon.toFixed(4)}). Clique ailleurs pour la déplacer.`;
  majBouton();
}
function majBouton() { majSource(); }

// ------------------------------------------------------------------ recherche d'adresse (Base Adresse Nationale)
let tSugg = null, sugg = [];
$("q").addEventListener("input", () => {
  clearTimeout(tSugg);
  const q = $("q").value.trim();
  if (q.length < 3) { $("sugg").hidden = true; return; }
  tSugg = setTimeout(async () => {
    try {
      const r = await fetch(`https://api-adresse.data.gouv.fr/search/?q=${encodeURIComponent(q)}&limit=6&lat=43.6&lon=7.1`);
      sugg = ((await r.json()).features || []);
      $("sugg").innerHTML = sugg.map((f, i) => `<li data-i="${i}">${esc(f.properties.label)}</li>`).join("");
      $("sugg").hidden = !sugg.length;
    } catch (e) { $("sugg").hidden = true; }
  }, 250);
});
$("sugg").addEventListener("click", e => {
  const li = e.target.closest("li"); if (!li) return;
  const f = sugg[+li.dataset.i], [lon, lat] = f.geometry.coordinates;
  $("q").value = f.properties.label; $("sugg").hidden = true;
  const r = {municipality: 1500, locality: 700, street: 400}[f.properties.type] || 300;
  if (r > +$("rayon").value) { $("rayon").value = r; majRayon(); }
  placer(lat, lon, f.properties.label, true);
});
$("q").addEventListener("keydown", e => { if (e.key === "Enter" && sugg.length) { e.preventDefault(); $("sugg").querySelector("li")?.click(); } });
document.addEventListener("click", e => { if (!e.target.closest(".search")) $("sugg").hidden = true; });

// ------------------------------------------------------------------ formulaire
function majRayon() {
  const r = +$("rayon").value;
  $("rayon-v").textContent = r >= 1000 ? (r / 1000).toLocaleString("fr-FR") + " km" : r + " m";
  zone.setRadius(r); syncZone();
}
$("rayon").addEventListener("input", majRayon);
$("seuil").addEventListener("input", () => $("seuil-v").textContent = $("seuil").value);
const majDuree = () => { const n = +$("maxa").value || 0; $("duree").textContent = `Compter environ ${Math.max(1, Math.round(n * (cfg && cfg.lighthouse ? 1.2 : 0.45)))} min pour ${n} site(s) : chaque site est réellement exploré.`; };
$("maxa").addEventListener("input", majDuree);
document.querySelectorAll(".seg button").forEach(b => b.addEventListener("click", () => {
  mode = b.dataset.mode;
  document.querySelectorAll(".seg button").forEach(x => x.setAttribute("aria-checked", x === b));
  document.querySelectorAll(".opt").forEach(o => o.hidden = o.dataset.pour !== mode);
  majChip();
}));
const sourceGoogle = () => $("src-google").checked && gEtat && gEtat.cle;
function majSource() {
  const a = $("src-google").checked, k = gEtat && gEtat.cle;
  $("g-opts").hidden = !a || !k; $("g-cle-form").hidden = !a || !!k;
  if (!gEtat) return;
  const reste = Math.max(0, gEtat.plafond - gEtat.recherche);
  const nreq = groupesChoisis().reduce((t, g) => t + ({restauration: 3, beaute: 3, batiment: 3, garages: 2, commerces: 3, sante: 3, hebergement: 2, services: 3}[g] || 3), 0);
  $("g-quota").textContent = a && k ? `Environ ${nreq} à ${nreq * 3} recherches Google pour ce scan. Il en reste ${reste} gratuites ce mois-ci (plafond ${gEtat.plafond}).`
    : a ? "" : "Sources ouvertes seulement (Overture et Sirene) : tous les commerces, sans note Google.";
  $("lancer").disabled = !centre || !groupesChoisis().length || (a && !k);
}
$("src-google").addEventListener("change", majSource);
$("cle-scan-ok").addEventListener("click", async () => {
  try { gEtat = await api("/api/google", {method: "PUT", body: JSON.stringify({cle: $("cle-scan").value})}); } catch (e) {}
  majSource(); majGoogle();
});
const groupesChoisis = () => [...document.querySelectorAll("#groupes input:checked")].map(i => i.value);

$("lancer").addEventListener("click", async () => {
  $("err").hidden = true;
  try {
    const r = await api("/api/scans", {method: "POST", body: JSON.stringify({
      mode, lat: centre.lat, lon: centre.lon, rayon_m: +$("rayon").value, lieu,
      groupes: groupesChoisis(), chercher_site: $("chercher").checked, seuil_seo: +$("seuil").value, max_audits: +$("maxa").value || 25,
      source: sourceGoogle() ? "google" : "ouvertes", note_min: +$("note-min").value, avis_min: +$("avis-min").value || 0,
    })});
    ouvrirScan(r.id);
    chargerHisto();
  } catch (e) { $("err").textContent = e.message; $("err").hidden = false; }
});
$("stop").addEventListener("click", () => scanId && api(`/api/scans/${scanId}/arreter`, {method: "POST"}));
$("nouveau2").addEventListener("click", () => { $("nouveau").click(); $("side").scrollTop = 0; });
$("nouveau").addEventListener("click", () => {
  clearInterval(poll); scanId = null; resultats = []; couche.clearLayers(); fermerFiche(); ecrireMem({scan: null});
  $("p-scan").hidden = false; $("p-run").hidden = true; $("p-res").hidden = true; $("histo").value = ""; $("legend").innerHTML = "";
  if (centre) { zone.addTo(map); centreMk.addTo(map); }
  $("centre-hint").textContent = "Clique sur la carte pour placer le centre de la zone.";
  syncZone();
});
$("quit").addEventListener("click", async () => {
  if (!$("quit").dataset.sur) { $("quit").dataset.sur = "1"; $("quit").textContent = "Confirmer l'arrêt"; setTimeout(() => { delete $("quit").dataset.sur; $("quit").textContent = "Arrêter"; }, 4000); return; }
  try { await api("/api/arreter", {method: "POST"}); } catch(e) {}
  document.body.innerHTML = '<p style="padding:40px;font-size:18px">Scan ta ville est arrêté. Pour le relancer : clic sur l’icône Scan ta ville du Dock (ou double-clic sur « Démarrer Scan ta ville »).</p>';
});

// ------------------------------------------------------------------ mise à jour en un clic
async function verifierMaj() {
  try {
    const m = await api("/api/maj");
    if (m.dispo) { $("maj").hidden = false; $("maj").title = `Version ${m.distante} disponible (tu as ${m.locale}). Tes scans, vérifications et réglages sont gardés.`; }
  } catch (e) {}
}
$("maj").addEventListener("click", async () => {
  if (!$("maj").dataset.sur) { $("maj").dataset.sur = "1"; $("maj").textContent = "Confirmer"; setTimeout(() => { delete $("maj").dataset.sur; $("maj").textContent = "Mettre à jour"; }, 4000); return; }
  let avant = null;
  try { avant = (await api("/api/version")).version; await api("/api/maj", {method: "POST"}); }
  catch (e) { alerteMaj(e.message, true); return; }
  const voile = document.createElement("div"); voile.className = "maj-voile";
  voile.innerHTML = '<div><b>Mise à jour en cours…</b><p id="maj-etape">Préparation…</p><p class="muted">Ne ferme pas cette page : elle se recharge toute seule.</p></div>';
  document.body.appendChild(voile);
  const t0 = Date.now();
  const suivre = setInterval(async () => {
    try {
      const v = await api("/api/version");
      if (v.version !== avant) { clearInterval(suivre); location.reload(); return; }
      if (v.erreur) { clearInterval(suivre); voile.remove(); alerteMaj(v.erreur, true); return; }
      if (v.etape && $("maj-etape")) $("maj-etape").textContent = v.etape;
    } catch (e) { if ($("maj-etape")) $("maj-etape").textContent = "Redémarrage…"; }
    if (Date.now() - t0 > 600000) { clearInterval(suivre); voile.querySelector("div").innerHTML = "<b>La mise à jour prend trop de temps.</b><p>Clique sur « Arrêter », puis relance Scan ta ville depuis le Dock. Tes données sont intactes.</p>"; }
  }, 1500);
});
function alerteMaj(msg) {
  const voile = document.createElement("div"); voile.className = "maj-voile";
  voile.innerHTML = `<div><b>Mise à jour impossible</b><p>${esc(msg)}</p><p>Ta version actuelle et tes données sont intactes.</p><button class="ghost">Fermer</button></div>`;
  voile.querySelector("button").onclick = () => voile.remove();
  document.body.appendChild(voile);
}

// ------------------------------------------------------------------ suivi d'un scan
async function ouvrirScan(id, cadrer = true) {
  clearInterval(poll); scanId = id; fermerFiche(); ecrireMem({scan: id});
  let premier = true;
  const tick = async () => {
    const s = await api(`/api/scans/${id}`);
    if (scanId !== id) return;
    zone.setLatLng([s.lat, s.lon]).setRadius(s.rayon_m).addTo(map); centreMk.setLatLng([s.lat, s.lon]).addTo(map);
    if (premier) {
      // Le formulaire reste visible : il reprend la zone du scan affiché, pour le relancer avec d'autres réglages
      premier = false; scanCourant = s; centre = {lat: s.lat, lon: s.lon}; lieu = s.lieu;
      $("rayon").value = s.rayon_m; $("rayon-v").textContent = s.rayon_m >= 1000 ? (s.rayon_m / 1000).toLocaleString("fr-FR") + " km" : s.rayon_m + " m";
      $("centre-hint").textContent = "Zone du scan affiché. Pour en choisir une autre : « Nouveau scan », ou cherche une adresse.";
      majBouton();
    }
    syncZone();
    const fini = s.statut !== "en_cours";
    $("p-run").hidden = fini;
    $("run-titre").textContent = (s.mode === "sans_site" ? "Recherche des entreprises sans site" : "Audit des sites de la zone") + (s.lieu ? " · " + s.lieu : "");
    $("prog").style.width = Math.round((s.progression || 0) * 100) + "%";
    $("etape").textContent = s.etape || "";
    await chargerResultats(s);
    if (fini) clearInterval(poll);
  };
  await tick();
  if (cadrer) map.fitBounds(zone.getBounds(), {paddingTopLeft: [30, 130], paddingBottomRight: [410, 30]});
  poll = setInterval(() => tick().catch(() => {}), 2500);
}

function tagDe(r, s) {
  if (r.opposition) return ["t-opp", "Ne pas démarcher"];
  if (r.chaine) return ["t-opp", "Enseigne nationale"];
  if (s.mode === "seo_faible" && r.seo != null && r.audit_statut === "audite") {
    const cls = r.seo < 40 ? "t-faible" : r.seo < 60 ? "t-moyen" : "t-ok";
    return [cls, `SEO ${r.seo}`];
  }
  if (["aucun_site", "reseau_social", "domaine_mort", "inaccessible"].includes(r.site_statut)) return ["t-sans", {aucun_site: "Sans site", reseau_social: "Réseau social", domaine_mort: "Domaine mort", inaccessible: "Site HS"}[r.site_statut]];
  if (r.site_statut === "site") return ["t-ok", "Site"];
  return ["", "À vérifier"];
}
function couleur(r, s) {
  if (r.opposition) return COUL.gris;
  if (s.mode === "seo_faible") return r.retenue ? (r.seo < 40 ? COUL.faible : COUL.moyen) : (r.seo != null ? COUL.ok : COUL.gris);
  return r.retenue ? COUL.sans : COUL.gris;
}

let scanCourant = null, listeAffichee = [], aNoter = [], gEtat = null, gPoll = null;
// ------------------------------------------------------------------ filtres des résultats (sans relancer le scan)
const FILTRES = ["f-act", "f-note", "f-avis", "f-ligne", "f-fiab", "f-age", "f-situ", "f-seo", "f-tel", "f-siret"];
const lireFiltres = () => Object.fromEntries(FILTRES.map(id => [id, $(id).type === "checkbox" ? $(id).checked : $(id).value]));
const EN_LIGNE = ["meta", "Foursquare", "Microsoft", "Uberall"];
const plateformesEnLigne = r => (r.plateformes || []).filter(p => EN_LIGNE.includes(p)).length + ((r.presence || "").trim() && !(r.plateformes || []).includes("meta") ? 1 : 0);
function ageAns(r) { const d = r.date_creation ? new Date(r.date_creation) : null; return d && !isNaN(d) ? (Date.now() - d) / 31557600000 : null; }
// Note retenue : celle de Google (demandée pendant cette session) sinon celle relevée à la main
function noteDe(r) {
  if (r.google && r.google.note != null) return {n: +r.google.note, a: r.google.avis, src: "google", uri: r.google.uri};
  const v = r.verif || {};
  if (v.note_google != null) return {n: +v.note_google, a: v.nb_avis, src: "main"};
  return {n: null, a: null, src: r.google && r.google.introuvable ? "introuvable" : null};
}
const etoiles = nd => nd.n == null ? "" : `★ ${String(nd.n).replace(".", ",")}${nd.a != null ? ` (${nd.a} avis)` : ""}`;
function passe(r, f, s, sansNote) {
  if (f["f-act"] && r.groupe !== f["f-act"]) return false;
  const nd = noteDe(r), ng = sansNote ? null : nd.n, na = nd.a != null ? +nd.a : null;
  if (!sansNote) {
  if (f["f-note"] === "sans" && ng != null) return false;
  if (f["f-note"] === "moins4" && !(ng != null && ng < 4)) return false;
  if (/^[0-9.]+$/.test(f["f-note"] || "") && !(ng != null && ng >= +f["f-note"])) return false;
  if (f["f-avis"] && !(na != null && na >= +f["f-avis"])) return false;
  }
  const n = plateformesEnLigne(r);
  if (f["f-ligne"] === "ligne" && n < 1) return false;
  if (f["f-ligne"] === "deux" && n < 2) return false;
  if (f["f-ligne"] === "meta" && !(r.plateformes || []).includes("meta")) return false;
  if (f["f-ligne"] === "aucune" && n > 0) return false;
  if (f["f-fiab"] && !(r.confiance != null && r.confiance >= +f["f-fiab"])) return false;
  if (f["f-age"]) { const a = ageAns(r); if (a == null || a < +f["f-age"]) return false; }
  if (s.mode === "sans_site" && f["f-situ"] && r.site_statut !== f["f-situ"]) return false;
  if (s.mode === "seo_faible" && +f["f-seo"] < 100 && !(r.seo != null && r.seo <= +f["f-seo"])) return false;
  if (f["f-tel"] && !r.telephone) return false;
  if (f["f-siret"] && !r.siret) return false;
  return true;
}
function nbFiltres(f, s) {
  return FILTRES.filter(id => id === "f-seo" ? (s.mode === "seo_faible" && +f[id] < 100) : id === "f-situ" ? (s.mode === "sans_site" && f[id]) : f[id]).length;
}
const vuCarte = r => (r.sources || []).some(s => s !== "Sirene") ? 1 : 0;
async function chargerResultats(s) {
  scanCourant = s;
  resultats = await api(`/api/scans/${s.id}/resultats`);
  const c = s.compteurs || {};
  const voirOpp = $("voir-opp").checked;
  const f = lireFiltres();
  document.querySelectorAll("#filtres [data-pour]").forEach(x => x.hidden = x.dataset.pour !== s.mode);
  const groupesVus = [...new Map(resultats.map(r => [r.groupe, r.groupe_nom])).entries()].filter(([k]) => k).sort((a, b) => String(a[1]).localeCompare(b[1], "fr"));
  const actSel = $("f-act"), actVal = f["f-act"];
  actSel.innerHTML = `<option value="">Toutes</option>` + groupesVus.map(([k, n]) => `<option value="${esc(k)}">${esc(n || k)}</option>`).join("");
  actSel.value = groupesVus.some(([k]) => k === actVal) ? actVal : "";
  const base0 = resultats.filter(r => voirOpp || !r.opposition);
  const tot = base0.filter(r => passe(r, f, s));
  const ret = tot.filter(r => r.retenue);
  aNoter = base0.filter(r => (vue === "toutes" || r.retenue) && passe(r, f, s, true) && !r.google).map(r => r.id);
  majGoogle();
  const nf = nbFiltres(f, s);
  $("f-etat").textContent = nf ? `· ${nf} actif${nf > 1 ? "s" : ""}, ${base0.length - tot.length} masquée${base0.length - tot.length > 1 ? "s" : ""}` : "";
  $("p-res").hidden = !resultats.length && s.statut === "en_cours";
  $("n-ret").textContent = ret.length; $("n-tot").textContent = tot.length;
  $("n-opp").textContent = resultats.filter(r => r.opposition).length;
  const nr = ret.filter(r => !r.opposition).length, pl = nr > 1 ? "s" : "";
  const libMode = s.mode === "sans_site" ? `entreprise${pl} sans site` : `site${pl} avec une note SEO ≤ ${s.options.seuil_seo}`;
  $("res-titre").textContent = `${nr} ${libMode}`;
  const sous = [];
  if (s.options.source === "google") {
    if (c.entreprises != null) sous.push(`${c.entreprises} commerces actifs notés ${String(c.note_min).replace(".", ",")} ★ ou plus avec ${c.avis_min} avis ou plus sur Google Maps (${c.google_recherches} recherches Google), ${c.rattachees_sirene ?? 0} rattachés à Sirene`);
    if (c.google_message) sous.push(c.google_message);
  } else if (c.entreprises != null) sous.push(`${c.entreprises} entreprises trouvées dans la zone (Overture ${c.overture ?? "?"}, Sirene ${c.sirene ?? "?"})`);
  if (s.mode === "seo_faible" && c.sites_a_auditer != null) sous.push(`${c.audites || 0} site(s) audité(s) sur ${c.sites_a_auditer} avec un site`);
  if (c.sirene_tronque) sous.push("zone très dense : Sirene limité aux 1 500 premiers établissements, réduis le rayon pour tout voir");
  if (s.statut === "erreur") sous.push("Erreur : " + (s.erreur || ""));
  if (s.statut === "arrete" || s.statut === "interrompu") sous.push("scan arrêté avant la fin");
  sous.push(fdate(s.cree_le));
  $("res-sous").textContent = sous.join(" · ");
  const aRech = resultats.filter(r => r.a_recharger || (r.google_place_id && !r.google)).map(r => r.id);
  $("recharger").hidden = !aRech.length || !(gEtat && gEtat.cle) || (gEtat && gEtat.en_cours);
  $("recharger").textContent = `Recharger les noms et notes Google (${aRech.length} appel${aRech.length > 1 ? "s" : ""}${gEtat ? ` sur ${Math.max(0, gEtat.plafond - gEtat.fiche)} restants ce mois` : ""})`;
  $("recharger").onclick = () => demanderNotes(aRech);
  const liste = (vue === "retenues" ? ret : tot).slice().sort((a, b) =>
    s.mode === "seo_faible" ? ((a.seo ?? 999) - (b.seo ?? 999))
      : s.options.source === "google" ? (b.retenue - a.retenue) || ((noteDe(b).a || 0) - (noteDe(a).a || 0)) || String(a.nom).localeCompare(b.nom, "fr")
      : (b.retenue - a.retenue) || (vuCarte(b) - vuCarte(a)) || String(a.nom).localeCompare(b.nom, "fr"));
  listeAffichee = liste;
  $("liste").innerHTML = liste.length ? liste.map(r => {
    const [cls, t] = tagDe(r, s);
    return `<li data-id="${esc(r.id)}" class="${courant === r.id ? "cur" : ""}"><div><b>${esc(r.nom)}${r.verif && r.verif.amelioration_seo ? '<span class="seo-tag">SEO</span>' : ""}</b><small>${noteDe(r).n != null ? esc(etoiles(noteDe(r))) + (noteDe(r).src === "main" ? " relevée" : " Google Maps") + " · " : ""}${vuCarte(r) ? "" : "Sirene seul · "}${esc(r.groupe_nom || "")} · ${esc(r.adresse || r.commune || "")}</small></div><span class="tag ${cls}">${esc(t)}</span></li>`;
  }).join("") : `<li class="na" style="cursor:default">${s.statut === "en_cours" ? "Les résultats arrivent au fil du scan…" : (nf ? "Aucune entreprise ne correspond à ces filtres." : "Aucune entreprise ne correspond dans cette zone.")}</li>`;
  couche.clearLayers();
  const visibles = vue === "retenues" ? ret : tot;
  visibles.forEach(r => {
    if (r.lat == null) return;
    const m = L.circleMarker([r.lat, r.lon], {radius: r.retenue ? 8 : 5, color: "#fff", weight: 2.5, fillColor: couleur(r, s), fillOpacity: .95});
    m.bindTooltip(`${esc(r.nom)} · ${esc(tagDe(r, s)[1])}`);
    m.on("click", () => ouvrirFiche(r.id));
    couche.addLayer(m);
  });
  $("legend").innerHTML = s.mode === "sans_site"
    ? `<span><i style="background:${COUL.sans}"></i>sans site utilisable</span><span><i style="background:${COUL.gris}"></i>avec site ou non retenue</span>`
    : `<span><i style="background:${COUL.faible}"></i>SEO &lt; 40</span><span><i style="background:${COUL.moyen}"></i>SEO 40 à ${s.options.seuil_seo}</span><span><i style="background:${COUL.ok}"></i>SEO au-dessus</span><span><i style="background:${COUL.gris}"></i>non audité</span>`;
}
document.querySelectorAll(".tabs button").forEach(b => b.addEventListener("click", () => {
  vue = b.dataset.vue; document.querySelectorAll(".tabs button").forEach(x => x.setAttribute("aria-selected", x === b));
  if (scanCourant) chargerResultats(scanCourant);
}));
$("voir-opp").addEventListener("change", () => scanCourant && chargerResultats(scanCourant));
// ------------------------------------------------------------------ notes Google automatiques (quota gratuit)
async function chargerGoogle() { try { gEtat = await api("/api/google"); } catch (e) { gEtat = null; } majGoogle(); if (typeof majSource === "function") majSource(); }
function majGoogle() {
  const b = $("gbloc"); if (!b || !gEtat) return;
  const g = gEtat, reste = Math.max(0, g.plafond - g.recherche);
  if (!g.cle) {
    if ($("g-cle")) return;  // ne pas effacer la clé en cours de saisie
    b.innerHTML = `<b>Notes Google automatiques</b><p class="hint">Colle ta clé API Google Places (elle reste sur cet ordinateur).</p>
      <div class="row2"><input id="g-cle" type="password" autocomplete="off" placeholder="AIza…"><button class="ghost" id="g-cle-ok" type="button">Enregistrer</button></div>`;
    $("g-cle-ok").onclick = async () => { gEtat = await api("/api/google", {method: "PUT", body: JSON.stringify({cle: $("g-cle").value})}); majGoogle(); };
    return;
  }
  const n = Math.min(aNoter.length, reste);
  b.innerHTML = `<b>Notes Google automatiques</b>
    <p class="hint">Ce mois-ci : ${g.recherche} recherche(s) et ${g.fiche} fiche(s) sur ${g.plafond} chacune. Au-delà, l'appli s'arrête : tu restes dans la partie gratuite.</p>
    ${g.en_cours ? `<p class="hint">Demande en cours : ${g.fait} sur ${g.total}…</p>`
      : `<button class="ghost" id="g-go" type="button" ${n ? "" : "disabled"}>${!reste ? "Plafond gratuit du mois atteint" : aNoter.length ? `Demander la note de ${n} entreprise${n > 1 ? "s" : ""}` : "Toutes les entreprises affichées ont été demandées"}</button>`}
    ${g.message ? `<p class="hint err">${esc(g.message)}</p>` : ""}
    <p class="hint">Les notes Google restent en mémoire tant que l'appli est ouverte (règle de Google). Les notes relevées à la main sont gardées. <a href="#" id="g-cle-x">Changer la clé</a></p>`;
  const go = $("g-go");
  if (go) go.onclick = () => demanderNotes(aNoter.slice(0, n));
  $("g-cle-x").onclick = async ev => { ev.preventDefault(); gEtat = await api("/api/google", {method: "PUT", body: JSON.stringify({cle: ""})}); majGoogle(); };
}
async function demanderNotes(ids) {
  try { gEtat = await api("/api/google/notes", {method: "POST", body: JSON.stringify({ids})}); } catch (e) { alertG(e.message); return; }
  clearInterval(gPoll);
  gPoll = setInterval(async () => {
    await chargerGoogle();
    if (scanCourant) await chargerResultats(scanCourant);
    if (courant) { const e = await api(`/api/entreprises/${encodeURIComponent(courant)}`); if (courant === e.id) rendreFiche(e); }
    if (gEtat && !gEtat.en_cours) clearInterval(gPoll);
  }, 2000);
}
function alertG(m) { if (gEtat) { gEtat.message = m; majGoogle(); } }

const majFiltres = () => { $("f-seo-v").textContent = $("f-seo").value; ecrireMem({filtres: lireFiltres()}); if (scanCourant) chargerResultats(scanCourant); };
FILTRES.forEach(id => $(id).addEventListener(id === "f-seo" ? "input" : "change", majFiltres));
$("f-raz").addEventListener("click", () => { FILTRES.forEach(id => { if ($(id).type === "checkbox") $(id).checked = false; else $(id).value = id === "f-seo" ? 100 : ""; }); majFiltres(); });
$("filtres").addEventListener("toggle", () => ecrireMem({filtresOuverts: $("filtres").open}));

// Export CSV de la liste affichée (onglet, filtres et case « opposées » compris), lisible par Excel
$("csv").addEventListener("click", () => {
  const nomPl = p => (cfg && cfg.plateformes && cfg.plateformes[p]) || p;
  const lignes = [["Nom officiel (Sirene)", "Activité", "Adresse", "Code postal", "Commune", "Téléphone", "SIRET", "Raison sociale", "Créée le",
    "Situation du site", "Site", "Présence en ligne", "Fiabilité de la fiche", "Note SEO", "Note GEO", "Note globale", "Motif",
    "Fiche Google Maps", "Note Google relevée", "Nombre d'avis relevé", "Statut de vérification", "Remarque", "Ne pas démarcher"]];
  listeAffichee.forEach(r => {
    const v = r.verif || {};
    const o = r.off || r;
    lignes.push([r.nom_officiel || "", r.groupe_nom, o.adresse, o.code_postal, o.commune, o.telephone, r.siret, r.raison_sociale, r.date_creation,
      r.site_libelle, r.site_url, (r.plateformes || []).filter(p => EN_LIGNE.includes(p)).map(nomPl).concat((r.presence || "").split(",").map(x => x.trim()).filter(Boolean)).join(" / "),
      r.confiance != null ? String(r.confiance).replace(".", ",") : "", r.seo, r.geo, r.global_, r.motif,
      r.google_place_id ? `https://www.google.com/maps/place/?q=place_id:${r.google_place_id}` : "",
      v.note_google != null ? String(v.note_google).replace(".", ",") : "", v.nb_avis ?? "",
      [v.existence, v.site, v.amelioration_seo ? "amélioration SEO" : null].filter(Boolean).join(" / "), v.note, r.opposition ? "oui" : ""]);
  });
  const cell = x => { const t = String(x ?? ""); return /[";\n\r]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t; };
  const csv = "\ufeff" + lignes.map(l => l.map(cell).join(";")).join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], {type: "text/csv;charset=utf-8"}));
  a.download = `scan-${scanCourant ? scanCourant.id : "export"}.csv`;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
});
$("liste").addEventListener("click", e => { const li = e.target.closest("li[data-id]"); if (li) ouvrirFiche(li.dataset.id); });

// ------------------------------------------------------------------ historique
async function chargerHisto() {
  const l = await api("/api/scans");
  $("histo").innerHTML = l.length ? `<option value="">Choisir un scan…</option>` + l.map(s =>
    `<option value="${s.id}">${esc(new Date(s.cree_le).toLocaleDateString("fr-FR"))} · ${s.mode === "sans_site" ? "Sans site" : "SEO faible"} · ${esc(s.lieu || "point choisi")} · ${s.compteurs && s.compteurs.retenues != null ? s.compteurs.retenues + " retenues" : esc(s.statut)}</option>`).join("")
    : `<option value="">Aucun scan pour l'instant</option>`;
  if (scanId) $("histo").value = scanId;
}
$("histo").addEventListener("change", () => { if ($("histo").value) ouvrirScan(+$("histo").value); });

// ------------------------------------------------------------------ fiche entreprise
const EXIST = [["actif","Commerce existant et actif"],["ferme","Fermé ou inexistant"],["insuffisant","Informations insuffisantes"]];
const SITE = [["correct","Site correct"],["moyen","Site moyen"],["mediocre","Site médiocre"],["aucun","Aucun site"]];
const PRIO = {"élevé":["eleve","Élevée"],"moyen":["moyen","Moyenne"],"faible":["faible","Faible"]};
const AXE = {"seo":"SEO","geo":"GEO","seo+geo":"SEO et GEO"};

function fermerFiche() { $("fiche").hidden = true; courant = null; document.querySelectorAll(".liste li.cur").forEach(x => x.classList.remove("cur")); }

async function ouvrirFiche(id) {
  courant = id;
  document.querySelectorAll(".liste li").forEach(x => x.classList.toggle("cur", x.dataset.id === id));
  const e = await api(`/api/entreprises/${encodeURIComponent(id)}`);
  if (courant !== id) return;
  rendreFiche(e);
  if (e.lat != null) map.panTo([e.lat, e.lon]);
}

function rendreFiche(e) {
  const v = e.verif || {};
  const q = encodeURIComponent(`${e.nom} ${e.commune || ""}`);
  const sans = ["aucun_site","reseau_social","domaine_mort","inaccessible"].includes(e.site_statut);
  const det = e.site_detail || {};
  const site = safeUrl(e.site_url);
  const situ = `<div class="situ ${sans ? "s-sans" : e.site_statut === "site" ? "s-site" : ""}"><b>${esc(e.site_libelle)}</b>
    ${site ? `<a href="${esc(site)}" target="_blank" rel="noopener">${esc(site)}</a><br>` : ""}
    ${det.origine ? `<span class="small">Origine : ${esc(det.origine)}${det.preuve ? ` (preuve : ${esc(det.preuve)})` : ""}</span><br>` : ""}
    ${e.site_declare && !site ? `<span class="small">Adresse déclarée : ${esc(e.site_declare)}${det.type ? ` (${esc(det.type)})` : ""}</span><br>` : ""}
    ${det.domaines_testes && det.domaines_testes.length ? `<span class="small">Domaines probables testés sans preuve : ${esc(det.domaines_testes.join(", "))}</span><br>` : ""}
    ${det.raison ? `<span class="small">${esc(det.raison)}</span><br>` : ""}
    ${e.site_verifie_le ? `<span class="small">Vérifié le ${esc(fdate(e.site_verifie_le))}</span>` : ""}</div>`;
  $("fiche").innerHTML = `<button class="x" id="fx" aria-label="Fermer">×</button>
    <h2>${esc(e.nom)}</h2>
    <p class="meta">${esc(e.groupe_nom || "")}${e.categorie ? " · " + esc(e.categorie.replace(/_/g, " ")) : ""} · ${esc(e.adresse || "")} ${esc(e.code_postal || "")} ${esc(e.commune || "")}</p>
    ${e.chaine ? `<div class="opp">Enseigne ou réseau national : le site dépend du réseau, ce n'est pas un prospect pour un site sur mesure.</div>` : ""}
    ${!(e.sources || []).some(s => s !== "Sirene") ? `<div class="opp">Établissement vu seulement dans Sirene : aucun commerce repéré sur les cartes à cette adresse. Il peut s'agir d'un artisan qui travaille sans boutique, ou d'une activité peu visible : à vérifier.</div>` : ""}
    ${e.opposition ? `<div class="opp"><b>Ne pas démarcher.</b> Cette entreprise s'est opposée à l'utilisation de ses données Sirene pour la prospection commerciale. Elle est masquée des listes et des exports par défaut.</div>` : ""}
    <div class="links">
      <a href="https://www.google.com/search?q=${q}" target="_blank" rel="noopener">Rechercher sur le web</a>
      <a href="https://www.openstreetmap.org/?mlat=${+e.lat}&mlon=${+e.lon}#map=19/${+e.lat}/${+e.lon}" target="_blank" rel="noopener">OpenStreetMap</a>
      ${e.siret ? `<a href="https://annuaire-entreprises.data.gouv.fr/etablissement/${esc(e.siret)}" target="_blank" rel="noopener">Fiche entreprise</a>` : ""}
      ${(e.presence || "").split(",").map(s => s.trim()).filter(safeUrl).slice(0, 2).map(s => `<a href="${esc(s)}" target="_blank" rel="noopener">${esc(new URL(s).hostname.replace("www.", ""))}</a>`).join("")}
    </div>
    ${situ}
    <dl>
      <dt>Téléphone</dt><dd>${val(e.telephone)}</dd>
      <dt>SIRET</dt><dd>${val(e.siret)}</dd>
      <dt>Raison sociale</dt><dd>${val(e.raison_sociale)}</dd>
      <dt>Activité (NAF)</dt><dd>${val(e.naf)}</dd>
      <dt>Créée le</dt><dd>${val(e.date_creation)}</dd>
      <dt>Effectif</dt><dd>${val(e.effectif)}</dd>
      <dt>Présence en ligne</dt><dd>${(e.plateformes || []).filter(p => EN_LIGNE.includes(p)).length ? esc(e.plateformes.filter(p => EN_LIGNE.includes(p)).map(p => (cfg.plateformes || {})[p] || p).join(", ")) : '<span class="na">aucune plateforme repérée</span>'}</dd>
      <dt>Fiabilité de la fiche</dt><dd>${e.confiance != null ? esc(String(e.confiance).replace(".", ",")) + " sur 1 (indice Overture)" : '<span class="na">non disponible</span>'}</dd>
      <dt>Sources</dt><dd>${esc((e.sources || []).concat((e.plateformes || []).filter(p => !EN_LIGNE.includes(p)).map(p => (cfg.plateformes || {})[p] || p)).join(", "))}</dd>
    </dl>
    ${auditBlock(e)}
    <h3 class="sec">Note Google</h3>
    ${e.google && e.google.note != null ? `<p class="gauto"><b>${esc(etoiles({n: e.google.note, a: e.google.avis}))}</b> · ${safeUrl(e.google.uri) ? `<a href="${esc(e.google.uri)}" target="_blank" rel="noopener">Google Maps</a>` : "Google Maps"}${e.google.nom && e.google.nom !== e.nom ? ` · fiche « ${esc(e.google.nom)} »` : ""}</p>`
      : e.google && e.google.introuvable ? `<p class="hint">Google n'a pas de fiche à moins de 150 m avec un nom proche.</p>`
      : (gEtat && gEtat.cle ? `<p><button class="ghost" id="g-une" type="button">Demander la note à Google</button></p>` : "")}
    <div class="gnote">
      <a class="btn" href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent([e.nom, e.adresse, e.code_postal, e.commune].filter(Boolean).join(" "))}" target="_blank" rel="noopener">Ouvrir sur Google Maps</a>
      <label for="g-note">Note<input id="g-note" type="text" inputmode="decimal" placeholder="4,5" value="${v.note_google != null ? esc(String(v.note_google).replace(".", ",")) : ""}"></label>
      <label for="g-avis">Avis<input id="g-avis" type="number" min="0" step="1" placeholder="120" value="${v.nb_avis ?? ""}"></label>
      <span class="save" id="g-save">${v.note_google != null ? "Relevée à la main" : "Ou recopie la note affichée sur Google Maps"}</span>
    </div>
    <h3 class="sec">Ma vérification</h3>
    <div class="decide">
      <div class="row">${EXIST.map(([k, t]) => `<button class="st" data-f="existence" data-v="${k}" aria-pressed="${v.existence === k}">${t}</button>`).join("")}</div>
      <div class="row r4">${SITE.map(([k, t]) => `<button class="st" data-f="site" data-v="${k}" aria-pressed="${v.site === k}">${t}</button>`).join("")}</div>
      <div class="row"><button class="st" data-f="amelioration_seo" aria-pressed="${!!v.amelioration_seo}">Amélioration SEO</button></div>
      <textarea id="note" placeholder="Remarque (facultatif)">${esc(v.note || "")}</textarea>
      <span class="save" id="save">${v.maj ? "Enregistré le " + esc(fdate(v.maj)) : ""}</span>
    </div>`;
  $("fiche").hidden = false;
  $("fx").onclick = fermerFiche;
  $("fiche").querySelectorAll(".st").forEach(b => b.onclick = async () => {
    const f = b.dataset.f;
    const valeur = f === "amelioration_seo" ? !(v.amelioration_seo) : (v[f] === b.dataset.v ? null : b.dataset.v);
    await enregistrer(e, {[f]: valeur});
  });
  $("note").onchange = () => enregistrer(e, {note: $("note").value.trim()});
  const sauverNote = () => {
    const t = $("g-note").value.trim().replace(",", "."), a = $("g-avis").value.trim();
    const n = t === "" ? null : +t, k = a === "" ? null : Math.round(+a);
    if (n !== null && !(n >= 1 && n <= 5)) { $("g-save").textContent = "La note doit être entre 1 et 5."; return; }
    if (k !== null && !(k >= 0)) { $("g-save").textContent = "Nombre d'avis invalide."; return; }
    enregistrer(e, {note_google: n === null ? null : Math.round(n * 10) / 10, nb_avis: k});
  };
  $("g-note").onchange = sauverNote; $("g-avis").onchange = sauverNote;
  if ($("g-une")) $("g-une").onclick = () => { $("g-une").disabled = true; demanderNotes([e.id]); };
  const ba = $("auditer");
  if (ba) ba.onclick = () => lancerAudit(e);
}

async function enregistrer(e, patch) {
  try {
    e.verif = await api(`/api/entreprises/${encodeURIComponent(e.id)}/verif`, {method: "PUT", body: JSON.stringify(patch)});
    rendreFiche(e);
    $("save").textContent = "Enregistré";
    if (scanCourant) chargerResultats(scanCourant);
  } catch (err) { $("save").textContent = "Échec de l'enregistrement : " + err.message; }
}

async function lancerAudit(e) {
  $("auditer").disabled = true; $("auditer").textContent = "Audit en cours (1 à 3 min)…";
  await api(`/api/entreprises/${encodeURIComponent(e.id)}/audit`, {method: "POST"});
  const t = setInterval(async () => {
    const r = await api(`/api/entreprises/${encodeURIComponent(e.id)}/audit`);
    if (!r.en_cours) { clearInterval(t); if (courant === e.id) ouvrirFiche(e.id); if (scanCourant) chargerResultats(scanCourant); }
  }, 4000);
}

function auditBlock(f) {
  const a = f.audit;
  const btn = f.site_url ? `<button class="ghost" id="auditer">${a && a.statut === "audite" ? "Refaire l'audit" : "Auditer ce site"}</button>` : "";
  const head = d => `<div class="audit-h"><h3>Audit SEO &amp; GEO</h3><span>${d ? "Audit du " + esc(fdate(d)) : ""} ${btn}</span></div>`;
  if (!a) return `<section class="audit">${head()}<div class="nosite"><b>${f.site_url ? "Audit non réalisé" : "Aucun site internet"}</b><span class="small">${f.site_url ? "Ce site n'a pas encore été audité." : "Pas de note : une note de 0 serait trompeuse."}</span></div></section>`;
  if (a.statut !== "audite") {
    const t = {aucun_site:"Aucun site internet", impossible:"Audit impossible", non_officiel:"Aucun site officiel", non_confirme:"Site non confirmé : audit non noté"}[a.statut] || esc(a.libelle);
    return `<section class="audit">${head(a.date_audit)}<div class="nosite"><b>${t}</b><span>${esc(a.raison || "")}</span>${a.presence ? `<div class="small">${esc(a.presence)}</div>` : ""}${a.statut !== "aucun_site" ? `<div class="small">Pas de note : une note de 0 serait trompeuse.</div>` : ""}</div></section>`;
  }
  const s = a.scores || {}, c = a.couverture || {};
  const v = {Bon:"bon",Correct:"correct","À améliorer":"ameliorer",Faible:"faible"}[(a.libelle || "").replace(" (note provisoire)","")] || "ameliorer";
  const row = (k, n) => `<div class="sub2"><b>${k}</b><div class="bar"><i style="width:${Math.max(0,Math.min(100,+n||0))}%"></i></div><em>${val(n)}/100</em></div>`;
  const pbs = a.problemes || [];
  const item = p => `<li><span class="pr pr-${(PRIO[p.priorite]||PRIO.faible)[0]}">${(PRIO[p.priorite]||PRIO.faible)[1]}</span><div><strong>${esc(p.titre)}<span class="ax">${esc(AXE[p.axe]||p.axe)}</span></strong><p>${esc(p.impact)}</p><p>Constat : ${esc(p.constat)}</p></div></li>`;
  const top = pbs.filter(p => p.priorite !== "faible"), low = pbs.filter(p => p.priorite === "faible");
  const cats = ax => (a.categories||[]).filter(x => x.axe === ax).map(x => `<div class="cat"><span>${esc(x.nom)}</span><div class="bar"><i style="width:${x.note == null ? 0 : Math.round(x.note / x.points * 100)}%"></i></div><em>${x.note == null ? "n. é." : (Math.round(x.note*10)/10).toString().replace(".",",")}/${x.points}</em></div>`).join("");
  const crit = (a.criteres||[]).map(x => `<tr><td class="n">${esc(x.id)}</td><td>${esc(x.titre)}</td><td class="n">${x.obtenus == null ? '<span class="na2">non évalué</span>' : String(Math.round(x.obtenus*10)/10).replace(".",",") + " / " + x.points}</td><td>${esc(x.constat)}</td></tr>`).join("");
  const lh = a.lighthouse ? `<div class="lh">${[["performance","Perf."],["seo","SEO techn."],["accessibilite","Access."],["bonnes_pratiques","Pratiques"]].map(([k,t]) => `<div><strong>${val(a.lighthouse[k])}</strong><span>${t}</span></div>`).join("")}</div><p class="small">Lighthouse mobile : LCP ${val(a.lighthouse.lcp_s)} s. Le « SEO » de Lighthouse ne contrôle que quelques bases techniques : ce n'est pas la note SEO ci-dessus.</p>` : `<p class="small">Vitesse non mesurée (Lighthouse absent ou en échec) : les critères de performance sont « non évalués ».</p>`;
  return `<section class="audit">${head(a.date_audit)}
    <div class="sc"><div class="big v-${v}"><strong>${val(s.global_)}<small>/100</small></strong><span>${esc(a.libelle)}</span></div>
      <div class="subs">${row("SEO", s.seo)}${row("GEO", s.geo)}
        <div class="cov">Couverture : <b>${val(c.globale)} %</b>${a.provisoire ? '<span class="prov">note provisoire</span>' : ""}. ${val(c.pages_analysees)} page(s) analysée(s). Note globale = 70 % SEO + 30 % GEO.</div>
        <div class="cov">Site audité : ${safeUrl(a.url) ? `<a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.url)}</a>` : esc(a.url)}${a.appartenance ? `<br>${esc(a.appartenance)}` : ""}</div></div></div>
    ${a.plafond ? `<p class="plaf">${esc(a.plafond)}</p>` : ""}
    ${pbs.length ? `<ul class="pbs">${top.map(item).join("")}</ul>${low.length ? `<details class="more"><summary>${low.length} problème(s) de priorité faible</summary><ul class="pbs">${low.map(item).join("")}</ul></details>` : ""}` : `<p class="small">Aucun problème détecté sur les critères évalués.</p>`}
    <details class="more"><summary>Détail de l'audit (${(a.criteres||[]).length} critères)</summary>
      <div class="cats"><div><h4>SEO ${val(s.seo)}/100</h4>${cats("seo")}</div><div><h4>GEO ${val(s.geo)}/100</h4>${cats("geo")}</div></div>
      ${lh}
      <div class="scroll"><table class="crit"><thead><tr><th>Réf.</th><th>Critère</th><th>Points</th><th>Constat</th></tr></thead><tbody>${crit}</tbody></table></div>
      <div class="small"><p><b>Non évalué</b> (exclu de la note) :</p><ul>${(a.non_evalues||[]).map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
    </details></section>`;
}

// ------------------------------------------------------------------ démarrage
(async () => {
  cfg = await api("/api/config");
  $("groupes").innerHTML = cfg.groupes.map(g => `<label class="tick"><input type="checkbox" value="${esc(g.cle)}" ${g.defaut ? "checked" : ""}> <span>${esc(g.nom)}</span></label>`).join("");
  $("groupes").addEventListener("change", majBouton);
  // Réglages et vue retrouvés tels qu'ils étaient à la dernière fermeture
  const m = lireMem();
  if (m.form) {
    const f = m.form;
    if (f.rayon) $("rayon").value = f.rayon;
    if (f.seuil) { $("seuil").value = f.seuil; $("seuil-v").textContent = f.seuil; }
    if (f.maxa) $("maxa").value = f.maxa;
    if (typeof f.chercher === "boolean") $("chercher").checked = f.chercher;
    if (Array.isArray(f.groupes)) document.querySelectorAll("#groupes input").forEach(i => i.checked = f.groupes.includes(i.value));
    if (typeof f.google === "boolean") $("src-google").checked = f.google;
    if (f.note_min) $("note-min").value = f.note_min;
    if (f.avis_min != null) $("avis-min").value = f.avis_min;
    if (f.mode) document.querySelector(`.seg button[data-mode="${f.mode}"]`)?.click();
  }
  majRayon(); majDuree();
  if (m.filtres) FILTRES.forEach(id => { if (id in m.filtres && id !== "f-act") { if ($(id).type === "checkbox") $(id).checked = !!m.filtres[id]; else $(id).value = m.filtres[id]; } });
  if (m.filtres && m.filtres["f-act"]) $("f-act").innerHTML = `<option value="${esc(m.filtres["f-act"])}" selected></option>`;
  $("f-seo-v").textContent = $("f-seo").value;
  $("filtres").open = !!m.filtresOuverts;
  if (m.vue) map.setView([m.vue[0], m.vue[1]], m.vue[2]);
  if (m.centre) { placer(m.centre.lat, m.centre.lon, m.centre.nom, false); if (m.centre.nom) $("q").value = m.centre.nom; }
  const sauverForm = () => ecrireMem({form: {mode, rayon: +$("rayon").value, seuil: +$("seuil").value, maxa: +$("maxa").value,
    chercher: $("chercher").checked, groupes: groupesChoisis(), google: $("src-google").checked, note_min: $("note-min").value, avis_min: +$("avis-min").value}});
  ["rayon", "seuil", "maxa", "chercher", "groupes", "src-google", "note-min", "avis-min"].forEach(id => $(id).addEventListener("change", sauverForm));
  document.querySelectorAll(".seg button").forEach(b => b.addEventListener("click", sauverForm));
  verifierMaj();
  await chargerGoogle();
  majSource();
  $("groupes").addEventListener("change", majSource);
  await chargerHisto();
  const scans = await api("/api/scans");
  const enCours = scans.find(s => s.statut === "en_cours");
  if (enCours) ouvrirScan(enCours.id, !m.vue);
  else if (m.scan && scans.some(s => s.id === m.scan)) ouvrirScan(m.scan, !m.vue);
})().catch(e => { $("err").textContent = "Le serveur local ne répond pas : " + e.message; $("err").hidden = false; });
