/* Native Home Assistant admin panel. No external JS, fonts or chart CDN. */
const DOMAIN = "ev_load_manager";
const VERSION = "0.5.10";
const CONFIG_URL = "/config/integrations/integration/ev_load_manager";
const PHASES = ["l1", "l2", "l3"];
const WORDS = {
  fr: {
    title:"Pilotage recharge VE", installation:"Installation", simulated:"Simulation", physical:"Installation réelle",
    settings:"Paramétrage", close:"Fermer", overall:"État de l'installation",
    normal:"Normal", overload:"Dépassement", unavailable:"Indisponible", phase:"Phase",
    limitTitle:"Limite de courant commune", numberMode:"Nombre", entityMode:"Entité", limitUnit:"Unité d’intensité", limitMixed:"Limites fixes différentes par phase", limitNote:"Une entité peut imposer une limite par phase ; en mode fixe, appliquez une valeur commune ou ajustez chaque phase.", fixedLimit:"Valeurs fixes (A)", limitSource:"Source de la limite", saveLimitSource:"Enregistrer la source de limite", commonLimit:"Valeur fixe commune", entity_limit:"Limite imposée par une entité.", invalid_limit_entity:"Sélectionnez une entité de limite en ampères.", limit_unavailable:"Limite indisponible : régulation suspendue", limit_available:"Limite de nouveau disponible", threshold:"Limite", margin:"Marge", excess:"Dépassement", apply:"Appliquer", current:"Courant total",
    total:"Total mesuré", other:"Hors bornes", colors:"Couleurs des bornes dans le tableau",
    history:"Évolution des intensités", historyWindow:"Durée affichée (min)", efficiency:"Taux d’efficacité", efficiencyHint:"Courant total / capacité totale",
    collecting:"Historique en cours de collecte", historyNote:"Mesures toutes les 5 s · depuis le chargement de l'intégration",
    dataGap:"Mesures indisponibles : le tracé est interrompu.", noHistory:"Aucun historique disponible.",
    chargers:"Bornes pilotées", charger:"Borne", status:"État", initial:"Mémorisée", setpoint:"Consigne",
    actual:"Mesures (A)", command:"Nouvelle consigne", modified:"Consigne modifiée", stopped:"Arrêt piloté",
    charging:"En charge", idle:"Inactive", waiting:"En attente", bounds:"Limites matérielles",
    audit:"Journal de régulation", details:"Calculs détaillés", emptyAudit:"Aucun événement enregistré.",
    configTitle:"Configuration de l'installation", configNote:"Modifier les entités recharge l'intégration. Utiliser les consignes et les limites du dashboard pour agir sans rechargement.",
    native:"Ouvrir les réglages Home Assistant", add:"Ajouter une borne", edit:"Modifier les bornes",
    configHelp:"Sur la page de l'intégration, choisir l'installation, Configurer pour les phases ou les délais, puis ajouter, modifier ou supprimer les sous-entrées de type Borne.",
    phaseEntity:"Capteur de courant général", sourcesTitle:"Sources de courant général", sourcesNote:"Sélectionnez les capteurs de courant par phase.", linkedNote:"Parking simulé : utilisez uniquement les trois sorties totales du simulateur lié.", sourceSaved:"Sources enregistrées. Rechargement de l’installation.", saveSources:"Enregistrer les sources", useOutputs:"Utiliser les sorties du simulateur", sourceVersion:"Interface et moteur non synchronisés : redémarrez Home Assistant après mise à jour.", simulator_missing:"Sorties du simulateur lié introuvables.", simulator_sources:"Utilisez les trois sorties du simulateur lié.", invalid_sources:"Sélectionnez trois capteurs de courant valides.", configured:"Source actuelle", chargerConfig:"Entités des bornes",
    control:"Commande", start:"Marche", stop:"Arrêt", notConfigured:"Non configurée", none:"Aucune borne configurée.",
    empty:"Aucune installation configurée.", loading:"Chargement du tableau de bord…", disconnected:"Impossible de charger le tableau de bord.",
    savedLimit:"Limite enregistrée. Régulation relancée.", sent:"Commande transmise. Confirmation affichée dans le journal.",
    invalid_value:"Saisir une valeur numérique valide.", invalid_limit:"Limite autorisée : 1 à 10 000 A (ampères entiers).",
    invalid_setpoint:"Consigne hors limites configurées.", pending:"Une commande est déjà en attente.",
    not_found:"Installation ou borne introuvable.", invalid:"La commande n'a pas pu être appliquée.",
    unknown:"Événement", reduction_policy_error:"Stratégie personnalisée refusée · stratégie équilibrée utilisée", calculation_start:"Calcul de correction", calculation_step:"Étape virtuelle",
    calculation_result:"Plan de correction", manual_limit:"Limite modifiée", manual_setpoint:"Consigne manuelle",
    commandEvent:"Commande envoyée", acknowledged:"Commande confirmée", ack_timeout:"Commande non confirmée",
    overloadEvent:"Seuil dépassé", overload_cleared:"Retour à la normale", error:"Erreur de régulation",
    physical_progress:"Variation physique du courant", reduce:"Réduction", restore:"Augmentation",
    prepare_restart:"Préparation reprise", startAction:"Redémarrage", stopAction:"Arrêt",
    minutes:"min", second:"s", remaining:"Excès résiduel", operation:"Actions correctives",
    diagnostic:"Télécharger le diagnostic", overload_persists:"Dépassement persistant",
    anticipated_overload:"Dépassement anticipé", residual_overload:"Dépassement non résolu",
    entity_confirmed:"Commande acceptée · attente physique", command_error:"Erreur de transmission", command_superseded:"Commande remplacée par une réduction plus forte",
    pending_commands:"Commandes en cours de confirmation", insufficient_capacity:"Marge insuffisante malgré les bornes disponibles",
    physical_response:"Réponse physique non confirmée", entity_state:"État de commande non confirmé", service_error:"Erreur de service HA",
    observed:"Consigne constatée", measured:"Courant mesuré", sequence:"Événement",
  },
  en: {
    title:"EV charging manager", installation:"Installation", simulated:"Simulation", physical:"Physical installation",
    settings:"Settings", close:"Close", overall:"Installation status",
    normal:"Normal", overload:"Overload", unavailable:"Unavailable", phase:"Phase",
    limitTitle:"Common current limit", numberMode:"Number", entityMode:"Entity", limitUnit:"Current unit", limitMixed:"Different fixed limits per phase", limitNote:"An entity can define the current limit per phase; in fixed mode apply a common value or adjust each phase.", fixedLimit:"Fixed values (A)", limitSource:"Limit source", saveLimitSource:"Save limit source", commonLimit:"Common fixed value", entity_limit:"Limit defined by an entity.", invalid_limit_entity:"Select a current-limit entity.", limit_unavailable:"Limit unavailable: regulation paused", limit_available:"Limit available again", threshold:"Limit", margin:"Headroom", excess:"Excess", apply:"Apply", current:"Total current",
    total:"Measured total", other:"Non-charger load", colors:"Charger colors in the table",
    history:"Current over time", historyWindow:"Displayed duration (min)", efficiency:"Utilization", efficiencyHint:"Total current / total capacity",
    collecting:"Collecting history", historyNote:"Samples every 5 s · since integration load",
    dataGap:"Unavailable readings: gaps are shown.", noHistory:"No history available.",
    chargers:"Managed chargers", charger:"Charger", status:"Status", initial:"Saved", setpoint:"Setpoint",
    actual:"Readings (A)", command:"New setpoint", modified:"Setpoint changed", stopped:"Stopped by manager",
    charging:"Charging", idle:"Idle", waiting:"Pending", bounds:"Hardware limits",
    audit:"Regulation journal", details:"Detailed calculations", emptyAudit:"No events recorded.",
    configTitle:"Installation configuration", configNote:"Changing entity mappings reloads the integration. Use dashboard setpoints and limits for changes without reloading.",
    native:"Open Home Assistant settings", add:"Add a charger", edit:"Manage chargers",
    configHelp:"On the integration page, choose the installation. Use Configure for phases and timings, then add, reconfigure or remove Charger subentries.",
    phaseEntity:"Supply current sensor", sourcesTitle:"Supply current sources", sourcesNote:"Select the current sensor for each phase.", linkedNote:"Simulated parking: only use the three total outputs of the linked simulator.", sourceSaved:"Sources saved. Reloading installation.", saveSources:"Save sources", useOutputs:"Use simulator outputs", sourceVersion:"Frontend and backend do not match: restart Home Assistant after updating.", simulator_missing:"Linked simulator outputs not found.", simulator_sources:"Use the three linked simulator outputs.", invalid_sources:"Select valid current sensors for each phase.", configured:"Current source", chargerConfig:"Charger entities",
    control:"Control", start:"Start", stop:"Stop", notConfigured:"Not configured", none:"No chargers configured.",
    empty:"No installation configured.", loading:"Loading dashboard…", disconnected:"Could not load the dashboard.",
    savedLimit:"Limit saved. Regulation requested.", sent:"Command submitted. See the journal for confirmation.",
    invalid_value:"Enter a valid numeric value.", invalid_limit:"Allowed limit: 1 to 10,000 A (whole amperes).",
    invalid_setpoint:"Setpoint outside configured limits.", pending:"A command is already pending.",
    not_found:"Installation or charger not found.", invalid:"The command could not be applied.",
    unknown:"Event", reduction_policy_error:"Custom strategy rejected · balanced strategy used", calculation_start:"Correction calculation", calculation_step:"Virtual step",
    calculation_result:"Correction plan", manual_limit:"Limit changed", manual_setpoint:"Manual setpoint",
    commandEvent:"Command sent", acknowledged:"Command confirmed", ack_timeout:"Command not confirmed",
    overloadEvent:"Limit exceeded", overload_cleared:"Overload cleared", error:"Regulation error",
    physical_progress:"Physical current changing", reduce:"Reduction", restore:"Increase",
    prepare_restart:"Prepare restart", startAction:"Restart", stopAction:"Stop",
    minutes:"min", second:"s", remaining:"Residual excess", operation:"Corrective actions",
    diagnostic:"Download diagnostics", overload_persists:"Persistent overload",
    anticipated_overload:"Anticipated overload", residual_overload:"Unresolved overload",
    entity_confirmed:"Command accepted · waiting for physical response", command_error:"Command dispatch error", command_superseded:"Command superseded by stronger shedding",
    pending_commands:"Commands awaiting confirmation", insufficient_capacity:"Insufficient available capacity",
    physical_response:"Physical response not confirmed", entity_state:"Command state not confirmed", service_error:"HA service error",
    observed:"Observed setpoint", measured:"Measured current", sequence:"Event",
  }
};

const STYLE = `
:host {
  display:block; min-height:100%; box-sizing:border-box; container-type:inline-size;
  background:var(--lovelace-background,var(--primary-background-color,#f3f5f8));
  color:var(--primary-text-color,#202b38); font:14px/1.45 var(--paper-font-body1_-_font-family,Roboto,Arial,sans-serif);
  --card:var(--card-background-color,#fff); --line:var(--divider-color,#dce2e8);
  --muted:var(--secondary-text-color,#637184); --accent:var(--primary-color,#1685b7);
  --good:var(--success-color,#16835a); --danger:var(--error-color,#c53e43);
  --warning:var(--warning-color,#ac690a); --total:var(--primary-text-color,#273b4d);
}
* {box-sizing:border-box}
[hidden] {display:none!important}
main {max-width:1800px;margin:0 auto;padding:24px clamp(12px,2.1vw,32px) 36px}
header,.heading,.card-head,.legend,.actions,.edit,.status-line {display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header,.heading,.card-head {justify-content:space-between}
header {margin-bottom:20px}
h1,h2,h3,p {margin:0}
h1 {font-size:26px;letter-spacing:-.4px;font-weight:650;line-height:1.2}
h2 {font-size:17px;font-weight:650}
h3 {font-size:14px;font-weight:650}
small, .muted {color:var(--muted);font-size:12px}
.subheading {display:flex;gap:8px;align-items:center;margin-top:5px;color:var(--muted);font-size:13px;flex-wrap:wrap}
.card {background:var(--card);border:1px solid var(--line);border-radius:12px;min-width:0}
.card-head {padding:14px 16px}
.card-body {padding:0 16px 14px}
.metrics {display:grid;grid-template-columns:repeat(3,minmax(0,1fr)) minmax(0,.8fr);gap:12px;margin-bottom:16px}
.metric {padding:14px 16px;min-width:0}
.metric strong {font-variant-numeric:tabular-nums;font-size:26px;line-height:1.2;font-weight:650;white-space:nowrap}
.metric .metric-value {display:flex;align-items:baseline;gap:6px;flex-wrap:wrap;margin:7px 0}
.metric .meter {height:7px;border-radius:6px;background:color-mix(in srgb,var(--muted) 15%,var(--card));overflow:hidden;margin:6px 0 7px}
.metric .meter span {display:block;height:100%;background:var(--good);border-radius:6px}
.metric.over .meter span {background:var(--danger)}
.metric.over strong {color:var(--danger)}
.metric .edit {margin-top:11px;padding-top:10px;border-top:1px solid var(--line)}
.metric .edit-label {font-size:12px;color:var(--muted)}
.status {display:inline-flex;align-items:center;gap:6px;color:var(--muted);font-size:12px;font-weight:600;white-space:nowrap}
.status:before {content:"";height:7px;width:7px;background:currentColor;border-radius:50%;flex:none}
.status.good {color:var(--good)}
.status.bad {color:var(--danger)}
.status.warn {color:var(--warning)}
.status.info {color:var(--accent)}
.pill {padding:3px 8px;border:1px solid var(--line);border-radius:20px;color:var(--muted);font-size:11px;font-weight:600}
.pill.simulated {color:var(--accent);border-color:color-mix(in srgb,var(--accent) 45%,var(--line))}
button,input,select,a.button {font:inherit;color:inherit}
button,a.button {display:inline-flex;align-items:center;justify-content:center;gap:6px;text-decoration:none;background:var(--card);border:1px solid var(--line);border-radius:7px;padding:8px 11px;font-size:13px;font-weight:600;white-space:nowrap;cursor:pointer;line-height:1.25}
button:hover:not(:disabled),a.button:hover {border-color:var(--accent)}
button.primary,a.primary {background:var(--accent);border-color:var(--accent);color:var(--text-primary-color,#fff)}
button:disabled {opacity:.48;cursor:not-allowed}
button:focus-visible,input:focus-visible,select:focus-visible,a:focus-visible {outline:2px solid var(--accent);outline-offset:2px}
input[type=number],select {border:1px solid var(--line);border-radius:6px;background:var(--card);padding:6px 8px;min-height:32px}
input[type=number] {width:78px;text-align:right;font-size:13px;font-variant-numeric:tabular-nums}
input:disabled {background:color-mix(in srgb,var(--muted) 8%,var(--card));color:var(--muted);border-color:transparent}
.edit input:not(:disabled) {border-color:color-mix(in srgb,var(--accent) 65%,var(--line))}
.edit {gap:6px;white-space:nowrap}
.edit .unit {font-size:12px;color:var(--muted)}
.edit button {padding:7px 9px;font-size:12px}
.main-grid {display:grid;grid-template-columns:minmax(0,1fr) minmax(265px,340px);align-items:start;gap:16px}
.left {display:grid;gap:14px;min-width:0}
.graphs {display:grid;gap:10px}
@container (min-width:1250px) {.graphs{grid-template-columns:repeat(3,minmax(0,1fr))}}
.graph {padding:12px 14px 9px;border:1px solid var(--line);border-radius:9px;min-width:0}
.graph .heading {margin-bottom:3px}
.graph-status {display:block;min-height:17px}
.graph-svg {width:100%;display:block;height:155px}
.graph-svg text {fill:var(--muted);font-size:11px;font-variant-numeric:tabular-nums}
.graph-svg .grid {stroke:var(--line);stroke-width:1}
.graph-svg .total {stroke:var(--total);stroke-width:2.4;fill:none;stroke-linejoin:round}
.graph-svg .limit {stroke:var(--danger);stroke-width:2;fill:none;stroke-dasharray:6 4}
.graph-svg .area {stroke:none;opacity:.76}
.graph-svg .area.other {opacity:.28;fill:var(--muted)}
.graph .tooltip {min-height:32px;color:var(--muted);font-size:11px;white-space:normal;font-variant-numeric:tabular-nums}
.legend {gap:14px;font-size:12px;color:var(--muted);margin:0 0 12px}
.legend span {display:inline-flex;align-items:center;gap:6px}
.legend i {display:inline-block;width:19px;height:0;border-top:2px solid var(--total)}
.legend i.limit {border-top:2px dashed var(--danger)}
.legend i.other {height:10px;border:0;background:var(--muted);opacity:.28;border-radius:2px}
.scroll {overflow:auto;max-height:67vh}
table {border-collapse:separate;border-spacing:0;font-variant-numeric:tabular-nums;width:100%;min-width:695px}
th,td {padding:9px 10px;text-align:left;border-bottom:1px solid var(--line);vertical-align:middle}
thead th {position:sticky;top:0;background:var(--card);z-index:1;font-size:11px;color:var(--muted);font-weight:650;white-space:nowrap}
td {font-size:13px;white-space:nowrap}
td.number {text-align:right}
td.name {max-width:280px;white-space:normal;font-weight:600}
td.live {background:color-mix(in srgb,var(--accent) 5%,var(--card))}
td .delta {font-size:11px;color:var(--warning);display:block}
tr.modified td:first-child {box-shadow:inset 4px 0 0 var(--warning)}
tr.modified td.setpoint {color:var(--warning);font-weight:650}
tr:last-child td {border-bottom:none}
.station {display:flex;align-items:center;gap:8px}
.swatch {height:10px;width:10px;display:inline-block;border-radius:3px;flex:none}
.audit {position:sticky;top:14px}
.audit .card-head {padding-bottom:10px}
.audit-filter {display:flex;align-items:center;gap:6px;padding:0 16px 12px;color:var(--muted);font-size:12px;border-bottom:1px solid var(--line);cursor:pointer}
.audit-filter input {accent-color:var(--accent)}
.audit-list {max-height:calc(100vh - 190px);min-height:250px;overflow:auto;padding:0 16px}
.event {padding:12px 0;border-bottom:1px solid var(--line)}
.event:last-child {border-bottom:none}
.event-top {display:flex;align-items:center;justify-content:space-between;gap:8px}
.event time {font-variant-numeric:tabular-nums;white-space:nowrap;color:var(--muted);font-size:11px}
.event-title {font-weight:650;font-size:12px;display:flex;align-items:center;gap:6px}
.event-title:before {content:"";width:7px;height:7px;border-radius:50%;background:currentColor;flex:none}
.event-title.bad {color:var(--danger)}
.event-title.warn {color:var(--warning)}
.event-title.good {color:var(--good)}
.event-title.info {color:var(--accent)}
.event-body {font-size:13px;margin-top:5px;overflow-wrap:anywhere}
.event-body > div {margin-top:3px}
details {margin-top:6px;color:var(--muted);font-size:12px}
summary {cursor:pointer;font-weight:600}
.empty {color:var(--muted);font-size:13px;padding:18px 0}
.sources-card {margin-bottom:16px}
.sources-card .card-body {display:grid;gap:10px}
.source-input {display:grid;gap:6px;min-width:0}
.source-input select {width:100%;min-width:0;max-width:100%}
.source-input small {overflow-wrap:anywhere}
.native-control {min-width:0;width:100%}
.native-control ha-entity-picker,.native-control ha-selector {display:block;width:100%;min-width:0}
.native-control small {color:var(--muted)}
.limit-value-row {display:grid;grid-template-columns:minmax(0,2fr) minmax(0,1fr);gap:8px;align-items:start}
.limit-value-row ha-selector {min-width:0}
.limit-controls {max-width:660px;display:grid;gap:9px}

.source-warning {color:var(--warning)}
.settings {margin-bottom:16px}
.settings .card-body {display:grid;gap:12px}
.settings-phases {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.mapping {border:1px solid var(--line);padding:10px;border-radius:7px;min-width:0}
.mapping code,.config-table code {font-size:11px;overflow-wrap:anywhere;white-space:normal;color:var(--muted)}
.mapping strong,.mapping code {display:block}
.config-table {max-height:360px;overflow:auto}
.config-table table {min-width:640px}
.config-table td {white-space:normal}
.config-table .mapping-value {display:block}
.notice {margin-bottom:14px;border:1px solid var(--line);border-left:3px solid var(--accent);padding:10px 12px;border-radius:7px;background:var(--card)}
.notice.error {border-left-color:var(--danger);color:var(--danger)}
.notice:empty {display:none}
@container (max-width:880px) {.main-grid{grid-template-columns:minmax(0,1fr)}.audit{position:static}.audit-list{max-height:460px}}
.history-range {display:flex;align-items:center;gap:6px;flex-wrap:wrap}.history-range input {width:80px;text-align:right}.efficiency .metric-value {margin-top:14px}
@container (max-width:900px) {.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}}
@container (max-width:570px) {.metrics,.settings-phases{grid-template-columns:1fr}.metric{padding:10px 14px}.metric .edit{margin-top:6px}.graph{padding:8px}.card-head{padding:12px}.card-body{padding:0 12px 12px}h1{font-size:22px}}
`;

const PICKER_WORDS={
  fr:{empty:"Non configurée",loading:"Chargement du sélecteur Home Assistant…",failed:"Sélecteur Home Assistant indisponible. Utilisez Paramétrage."},
  en:{empty:"Not configured",loading:"Loading Home Assistant selector…",failed:"Home Assistant selector unavailable. Open Settings."}
};
/** Use HA's own lazy-loaded controls, never a second entity-list implementation. */
let controlsPromise;
function loadNativeControls() {
  if (customElements.get("ha-entity-picker") && customElements.get("ha-selector")) return Promise.resolve();
  if (!controlsPromise) {
    // The Glance editor imports both ha-form (ha-selector) and hui-entity-editor (ha-entity-picker).
    // On a direct sidebar URL Lovelace may not have been loaded yet.
    const load = async () => {
      if (!window.loadCardHelpers) {
        await customElements.whenDefined("partial-panel-resolver");
        const resolver = document.createElement("partial-panel-resolver");
        await resolver._getRoutes([{url_path:"lovelace",component_name:"lovelace"}]).routes.lovelace.load();
      }
      const helpers = await window.loadCardHelpers();
      const card = await helpers.createCardElement({type:"glance",entities:[]});
      await card.constructor.getConfigElement();
      await Promise.all(["ha-entity-picker","ha-selector"].map(tag=>customElements.whenDefined(tag)));
    };
    let timeout;
    controlsPromise = Promise.race([load(),new Promise((_,reject)=>{
      timeout=setTimeout(()=>reject(new Error("HA controls not loaded")),15000);
    })]).finally(()=>clearTimeout(timeout)).catch(error=>{controlsPromise=null;throw error;});
  }
  return controlsPromise;
}

/** Keep drafts outside the native control while it is lazy-loaded. */
function nativeControl(parent,tag,initial,changed,messages) {
  const host=node(parent,"div","","native-control");
  const status=node(host,"small",messages.loading);
  const props={...initial};
  let element;
  const sync=()=>{if(element)for(const [key,value] of Object.entries(props))if(element[key]!==value)element[key]=value;};
  const mount=()=>{
    if(element)return;
    element=document.createElement(tag);
    sync();
    if(changed)element.addEventListener("value-changed",event=>{
      event.stopPropagation();
      if(props.disabled){sync();return;}
      changed(event.detail?.value);
      sync();
    });
    status.remove();
    host.append(element);
  };
  if(customElements.get(tag))mount();
  else loadNativeControls().then(mount).catch(()=>{status.textContent=messages.failed;status.classList.add("source-warning");});
  return {
    get value(){return props.value;},
    set value(value){props.value=value;sync();},
    get disabled(){return props.disabled;},
    set disabled(value){props.disabled=Boolean(value);sync();},
    setProps(values){Object.assign(props,values);sync();},
    host,
  };
}

function entityPicker(parent,label,onChange,messages,hass,clear=true) {
  let allowed = [];
  let signature;
  const control=nativeControl(parent,"ha-entity-picker",{
    hass,label,value:"",disabled:true,required:!clear,hideClearIcon:!clear,
    allowCustomEntity:false,showEntityId:true,includeEntities:[],
    placeholder:messages.empty,entityFilter:()=>false,
  },value=>{
    const next=value||"";
    if((next&&allowed.includes(next))||(!next&&clear)){
      if(next!==control.value){control.value=next;onChange();}
    }
  },messages);
  control.setOptions=(ids,ha)=>{
    const next=[...new Set(ids.filter(id=>typeof id==="string"&&id))];
    const current=JSON.stringify(next);
    if(current!==signature){
      signature=current;
      allowed=next;
      const permitted=new Set(next);
      control.setProps({includeEntities:next,entityFilter:entity=>permitted.has(entity.entity_id)});
    }
    control.setProps({hass:ha});
  };
  return control;
}

const finite = n => typeof n === "number" && Number.isFinite(n);
function node(parent, tag, content = "", cls = "") {
  const element = document.createElement(tag);
  if (content !== "") element.textContent = content;
  if (cls) element.className = cls;
  parent.append(element); return element;
}
function svgNode(parent, tag, attributes = {}, text = "") {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k,v] of Object.entries(attributes)) el.setAttribute(k, String(v));
  if (text) el.textContent = text;
  parent.append(el); return el;
}
const PALETTE = [
  "#2479c9", "#1a9c62", "#dd8a18", "#8d5bc8", "#0a9eb0",
  "#cf4d91", "#d34e35", "#748d27", "#5865bd", "#a76b3d",
  "#19a89b", "#bb454d", "#7388d8", "#b777b9", "#509428",
  "#226e8c", "#e5aa37", "#8f467c", "#5b9cbb", "#b74b26",
];
function chargerColors(rows) {
  // Sort stable subentry IDs rather than relying on dashboard row order.
  // Distinct colors for the current configuration; reconfigure resets history.
  const ids = rows.map(row=>row.id).sort();
  return new Map(ids.map((id,i)=>[id,PALETTE[i]||
    "hsl("+((i*137.508)%360)+" 65% "+(i%2===0?37:61)+"%)"]));
}
function seriesSegments(points, valueAt, maxGap = 15000) {
  const segments = []; let segment = [], previous;
  for (const point of points) {
    const value = valueAt(point);
    if (value === null || (previous !== undefined && point.time - previous > maxGap)) {
      if (segment.length) segments.push(segment);
      segment = [];
    }
    if (value !== null) segment.push({time:point.time,value});
    previous = point.time;
  }
  if (segment.length) segments.push(segment);
  return segments;
}
function linePath(segment, x, y, step = false) {
  return segment.map((p,i) => {
    const px=x(p.time), py=y(p.value);
    return i===0 ? "M"+px+" "+py : step ? " H"+px+" V"+py : " L"+px+" "+py;
  }).join("");
}
function graphData(points, ids, phaseIndex) {
  // Never infer missing measurements as zero. A missing configured charger
  // creates a gap in its whole stack, but the measured supply remains visible.
  return points.map(p => {
    const measured = ids.map(id => p.chargers[id]?.[phaseIndex]);
    let stack = null, sum = null;
    if (measured.every(v => finite(v) && v >= 0)) {
      stack = {}; sum = 0;
      ids.forEach((id,i) => {const base=sum;sum+=measured[i];stack[id]=[base,sum];});
    }
    const total = finite(p.total[phaseIndex]) ? p.total[phaseIndex] : null;
    const limit = finite(p.limit[phaseIndex]) ? p.limit[phaseIndex] : null;
    const other = sum !== null && total !== null && total >= sum ? [sum,total] : null;
    return {time:p.time,total,limit,stack,sum,other,raw:p};
  });
}

class Dashboard extends HTMLElement {
  constructor() {
    super(); this.attachShadow({mode:"open"});
    node(this.shadowRoot,"style",STYLE);
    this.main=node(this.shadowRoot,"main"); this.generation=0; this.historyByEntry=new Map();
    // Do not write HTMLElement.lang (a reflected attribute) in the constructor.
    // HA creates this element synchronously with document.createElement().
    this.minutes=120; this.entries=[]; this.localeKey="fr"; this.words=WORDS.fr;
    this.awaitingSnapshot=true; this.refreshError=false; this.applying=false;
  }
  set hass(v) {
    this._hass=v;
    if(this.isConnected && !this.timer) this.connectedCallback();
  }
  connectedCallback() {
    if(this.timer) return;
    if(!this.shell){
      this.localeKey=this.readLocale();
      this.words=WORDS[this.localeKey];
      this.buildShell();
      this.setNotice(this.t("loading"));
    }
    this.timer=setInterval(()=>this.refresh(),1500); this.refresh();
    if (typeof ResizeObserver !== "undefined") {
      this.resizeObserver = new ResizeObserver(()=>{
        const width = this.clientWidth;
        if(width!==this.lastWidth){this.lastWidth=width;if(this.view)this.renderCharts(this.view.entry,true);}
      });
      this.resizeObserver.observe(this);
    }
  }
  disconnectedCallback() {clearInterval(this.timer);this.timer=null;this.resizeObserver?.disconnect();this.resizeObserver=null;}
  readLocale() {return (this._hass?.language||"fr").toLowerCase().startsWith("fr")?"fr":"en";}
  t(key) {return this.words[key] || key;}
  fmt(v,digits=1) {return finite(v)?new Intl.NumberFormat(this.localeKey,{minimumFractionDigits:digits,maximumFractionDigits:digits}).format(v):"—";}
  amps(v,digits=1) {return finite(v)?this.fmt(v,digits)+" A":"—";}
  time(v,seconds=false) {const date=new Date(v);return Number.isFinite(date.getTime())?new Intl.DateTimeFormat(this.localeKey,{hour:"2-digit",minute:"2-digit",...(seconds?{second:"2-digit"}:{})}).format(date):"—";}
  button(parent, label, action, cls="") {const b=node(parent,"button",label,cls);b.type="button";b.onclick=action;return b;}
  link(parent,label,primary=false) {const a=node(parent,"a",label,"button"+(primary?" primary":""));a.href=CONFIG_URL;return a;}
  setNotice(text,error=false) {this.notice.textContent=text;this.notice.classList.toggle("error",error);}
  makeEditor(parent,kind,target,min,max,label) {
    const box=node(parent,"div","","edit");
    const input=node(box,"input");input.type="number";input.step="1";input.min=kind==="setpoint"?Math.ceil(min):min;input.max=kind==="setpoint"?Math.floor(max):max;input.required=true;
    input.setAttribute("aria-label",label);node(box,"span","A","unit");
    const editor={input,kind,target,dirty:false,current:null,locked:false};
    editor.button=this.button(box,this.t("apply"),()=>this.apply(editor));
    input.addEventListener("input",()=>{editor.dirty=true;this.syncEditor(editor);});
    input.addEventListener("keydown",event=>{
      if(event.key==="Enter"&&!editor.button.disabled){event.preventDefault();this.apply(editor);}
      if(event.key==="Escape"){editor.dirty=false;this.syncEditor(editor);}
    });
    this.editors.add(editor);return editor;
  }
  setEditor(editor,value,locked=false,min=null,max=null) {
    editor.current=value;editor.locked=locked;
    if(finite(min))editor.input.min=editor.kind==="setpoint"?Math.ceil(min):min;
    if(finite(max))editor.input.max=editor.kind==="setpoint"?Math.floor(max):max;
    if(editor.dirty && finite(value) && Number(editor.input.value)===value)editor.dirty=false;
    this.syncEditor(editor);
  }
  syncEditor(editor) {
    const unavailable=!finite(editor.current)&&!editor.allowEmpty;
    editor.input.disabled=editor.locked||unavailable||this.applying;
    if(!editor.dirty)editor.input.value=finite(editor.current)?editor.current:"";
    editor.button.disabled=editor.input.disabled||!editor.dirty||!editor.input.checkValidity()||
      !Number.isFinite(editor.input.valueAsNumber)||editor.input.valueAsNumber===editor.current;
  }
  buildStrategies(parent,entryId) {
    const fr=this.readLocale()==="fr";
    const tr=(f,e)=>fr?f:e;
    node(parent,"h3",tr("Stratégies de pilotage","Regulation strategies"));
    node(parent,"p",tr("Importer des fichiers Jinja. Une seule stratégie par installation ; le moteur intégré complète les décisions.","Import Jinja files. One active strategy per installation; the built-in planner completes decisions."),"muted");
    const controls=node(parent,"div","","actions"), selector=node(controls,"select");
    selector.setAttribute("aria-label",tr("Stratégie","Strategy"));
    const file=node(controls,"input");file.type="file";file.accept=".jinja,.j2";file.setAttribute("aria-label",tr("Fichier de stratégie","Strategy file"));
    const timing=node(controls,"label",tr("Stabilisation (s) ","Stability (s) "));
    const delay=node(timing,"input");delay.type="number";delay.min="0";delay.max="300";delay.step="1";delay.value="15";
    const feedback=node(parent,"p","","muted"), report=node(parent,"pre");report.style.whiteSpace="pre-wrap";
    const call=(action,args={})=>this._hass.callWS({type:DOMAIN+"/strategies",entry:entryId,action,...args});
    const download=(name,source,type="text/plain")=>{const url=URL.createObjectURL(new Blob([source],{type}));const a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
    const description=node(parent,"p","","muted");description.style.whiteSpace="pre-wrap";
    const editBox=node(parent,"div","","mapping");editBox.hidden=true;
    const editName=node(editBox,"input");editName.placeholder=tr("Identifiant du fichier","File identifier");
    editName.setAttribute("aria-label",tr("Identifiant de stratégie","Strategy identifier"));
    let editor;
    const setEditor=source=>{
      if(!editor)editor=nativeControl(editBox,"ha-selector",{hass:this._hass,selector:{template:{}},value:source,
        label:tr("Code Jinja (titre et description dans le commentaire initial)","Jinja code (title and description in initial comment)")},
        value=>{editor.value=value;},PICKER_WORDS[fr?"fr":"en"]);
      else editor.value=source;
      editBox.hidden=false;
    };
    let list={}, editingExisting=false;
    const run=async fn=>{try{await fn();}catch(e){feedback.textContent=e.message||String(e);}};
    const describe=()=>{
      const item=list[selector.value];
      description.textContent=item?item.description:tr(
        "Le moteur intégré équilibre les intensités par pas de 1 A, complète les baisses, arrête une borne au besoin, puis remonte les consignes sans dépasser le nominal ni la capacité disponible. Les augmentations restent temporisées et ne dépensent pas de courant libéré non confirmé.",
        "The built-in planner balances currents in 1 A steps, completes reductions, stops a charger if needed, then restores setpoints within nominal and available capacity. Upward changes are paced and never spend unconfirmed headroom.");
      remove.disabled=!item||item.builtin;
      edit.disabled=!item||item.builtin;
    };
    const update=data=>{
      list=data.strategies||{};
      selector.replaceChildren();let base=node(selector,"option",tr("Stratégie de repli","Built-in fallback"));base.value="";
      for(const [name,item] of Object.entries(list)){const o=node(selector,"option",item.title);o.value=name;}
      selector.value=data.selected||"";delay.value=String(data.delay??15);
      feedback.textContent=tr("Active : ","Active: ")+(list[data.selected]?.title||tr("Repli","Fallback"));
      describe();
    };
    selector.addEventListener("change",describe);
    this.button(controls,tr("Importer","Import"),()=>run(async()=>{const f=file.files?.[0];if(!f)return;if(f.size>16384)throw Error(tr("Fichier trop volumineux","File too large"));update(await call("upload",{name:f.name.replace(/\.(jinja|j2)$/i,""),source:await f.text()}));file.value="";}));
    this.button(controls,tr("Activer","Activate"),()=>run(async()=>update(await call("select",{name:selector.value}))));
    this.button(controls,tr("Enregistrer délai","Save delay"),()=>run(async()=>{if(!delay.checkValidity()||delay.value==="")return;await call("delay",{seconds:delay.valueAsNumber});feedback.textContent=tr("Délai enregistré","Delay saved");}));
    const remove=this.button(controls,tr("Supprimer","Delete"),()=>run(async()=>{if(selector.value&&!list[selector.value]?.builtin&&window.confirm(tr("Supprimer cette stratégie ?","Delete this strategy?")))update(await call("delete",{name:selector.value}));}));
    const edit=this.button(controls,tr("Modifier","Edit"),()=>run(async()=>{
      if(!selector.value||list[selector.value]?.builtin)return;
      editingExisting=true;editName.value=selector.value;editName.disabled=true;setEditor(await call("download",{name:selector.value}));
    }));
    this.button(controls,tr("Nouvelle stratégie","New strategy"),()=>{editingExisting=false;editName.value="";editName.disabled=false;setEditor("{# title: Nouveau titre\ndescription: Décrire la politique de pilotage.\n#}\n{{ {} | tojson }}");});
    this.button(editBox,tr("Enregistrer la stratégie","Save strategy"),()=>run(async()=>{
      update(await call(editingExisting?"edit":"upload",{name:editName.value,source:editor.value}));editBox.hidden=true;
    }));
    this.button(editBox,tr("Annuler","Cancel"),()=>{editBox.hidden=true;});
    this.button(controls,tr("Télécharger","Download"),()=>run(async()=>{if(selector.value)download(selector.value+".jinja",await call("download",{name:selector.value}));}));
    this.button(controls,tr("Tester (12 cas)","Test (12 cases)"),()=>run(async()=>{feedback.textContent=tr("Test virtuel en cours…","Offline test running…");const data=await call("test",{name:selector.value,seed:Math.floor(Math.random()*2147483647)});const cases=data.cases||[];report.textContent=cases.map((c,i)=>`${i+1}. ${c.mode}: ${c.feasible?(c.pass?"OK":"!"):"N/A"} | ${c.efficiency_before.toFixed(1)}% → ${c.efficiency_after.toFixed(1)}% | ${tr("rejets","rejected")}: ${Object.keys(c.rejected).length} | ${c.feasible?"":tr("impossible / aucune marge","infeasible / no headroom")}`).join("\n");feedback.textContent=`${cases.filter(c=>c.pass).length}/${cases.filter(c=>c.feasible).length} · ${tr("non applicables","not applicable")}: ${cases.filter(c=>!c.feasible).length} · seed ${data.seed}`;download("strategie-test.json",JSON.stringify(data,null,2),"application/json");}));
    const examples=node(parent,"div","","actions");
    for(const [name,label,en] of [["optimisation_maximale","Optimisation maximale","Maximum utilization"],["gros_consommateurs","Gros consommateurs","Largest consumers"]])this.button(examples,tr(label,en)+" (.jinja)",()=>run(async()=>download(name+".jinja",await call("example",{name}))));
    run(async()=>update(await call("list")));
  }
  async downloadDiagnostics() {
    if(!this.selected)return;
    try {
      const data=await this._hass.callWS({type:DOMAIN+"/diagnostics",entry:this.selected});
      const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
      const link=document.createElement("a");link.href=url;link.download="ev-load-manager-"+new Date().toISOString().replaceAll(":","-")+".json";link.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(error){this.setNotice(error.message||String(error),true);}
  }
  async apply(editor) {
    if(this.applying||editor.button.disabled)return;
    const entryId=this.selected;
    const value=editor.input.valueAsNumber;
    if(!editor.input.checkValidity()||!Number.isFinite(value))return;
    this.applying=true;this.installPicker.disabled=true;this.generation++;this.setNotice("");
    for(const ed of this.editors)this.syncEditor(ed);
    try {
      await this._hass.callWS({type:DOMAIN+"/manual",entry:entryId,kind:editor.kind,target:editor.target,value});
      editor.dirty=false;
      this.setNotice(this.t(editor.kind==="limit"?"savedLimit":"sent"));
    } catch(error) {
      this.setNotice(this.words[error.code]||error.message||this.t("invalid"),true);
    } finally {this.applying=false;this.installPicker.disabled=false;this.refresh();for(const ed of this.editors)this.syncEditor(ed);}
  }
  async refresh() {
    if(!this._hass||this.fetching||this.applying)return;
    const generation=this.generation;this.fetching=true;
    try {
      const entries=await this._hass.callWS({type:DOMAIN+"/dashboard"});
      if(generation!==this.generation)return;
      const language=this.readLocale();
      if(language!==this.localeKey||!this.shell){this.localeKey=language;this.words=WORDS[language];this.buildShell();}
      this.entries=entries;
      const ids=new Set(entries.map(e=>e.id));
      for(const id of this.historyByEntry.keys())if(!ids.has(id))this.historyByEntry.delete(id);
      if(!entries.some(e=>e.id===this.selected))this.selected=entries[0]?.id;
      this.syncSelector();
      if(this.awaitingSnapshot||this.refreshError){
        this.awaitingSnapshot=false;
        this.refreshError=false;
        this.setNotice("");
      }
      const entry=entries.find(e=>e.id===this.selected);
      if(!entry){this.body.replaceChildren();this.view=null;node(this.body,"p",this.t("empty"),"empty");return;}
      const previous=this.historyByEntry.get(entry.id);
      if(previous&&previous.stream!==entry.history_stream)this.historyByEntry.delete(entry.id);
      this.render(entry);
      const cache=this.historyByEntry.get(entry.id);
      if(entry.history_stream&&(!cache||cache.stream!==entry.history_stream||cache.seq!==entry.history_seq)){
        try {
          const result=await this._hass.callWS({type:DOMAIN+"/history",entry:entry.id,
            ...(cache?{stream:cache.stream,after:cache.seq}:{})});
          const points=result.reset||!cache?result.points:[...cache.points,...result.points];
          const cutoff=(points.at(-1)?.time||0)-(result.window_minutes||360)*60000;
          const bounded=points.filter(p=>p.time>=cutoff).slice(-361);
          this.historyByEntry.set(entry.id,{stream:result.stream,seq:result.seq,points:bounded});
          if(generation===this.generation&&this.selected===entry.id)this.renderCharts(entry);
        }catch(error){if(generation===this.generation)this.setNotice(error.message||this.t("noHistory"),true);}
      }
    }catch(error){
      if(!this.shell)this.buildShell();
      this.refreshError=true;
      this.setNotice(error?.message||this.t("disconnected"),true);
    }finally{
      this.fetching=false;
      if(generation!==this.generation&&!this.applying)this.refresh();
    }
  }
  buildShell() {
    this.main.replaceChildren();this.view=null;this.shell=true;
    const header=node(this.main,"header");
    const title=node(header,"div");node(title,"h1",this.t("title"));
    const sub=node(title,"div","","subheading");node(sub,"small","v"+VERSION,"version");this.installationName=node(sub,"span");this.installationType=node(sub,"span","","pill");
    const actions=node(header,"div","","actions");
    this.installPicker=node(actions,"select");this.installPicker.setAttribute("aria-label",this.t("installation"));
    this.installPicker.onchange=()=>{
      if(this.applying)return;
      this.selected=this.installPicker.value;this.generation++;this.view=null;this.setNotice("");
      const e=this.entries.find(e=>e.id===this.selected);if(e)this.render(e);this.refresh();
    };
    this.settingsButton=this.button(actions,this.t("settings"),()=>{
      if(!this.view)return;this.view.settings.hidden=!this.view.settings.hidden;
      this.settingsButton.setAttribute("aria-expanded",String(!this.view.settings.hidden));
    });
    this.settingsButton.setAttribute("aria-expanded","false");
    this.button(actions,this.t("diagnostic"),()=>this.downloadDiagnostics());
    this.settingsButton.disabled=true;
    this.installPicker.hidden=true;
    this.notice=node(this.main,"div","","notice");this.notice.setAttribute("role","status");
    this.body=node(this.main,"div");
  }
  syncSelector() {
    const signature=JSON.stringify(this.entries.map(e=>[e.id,e.name]));
    if(signature!==this.selectorSignature||this.installPicker.options.length!==this.entries.length){
      this.installPicker.replaceChildren();
      for(const e of this.entries){const o=node(this.installPicker,"option",e.name);o.value=e.id;}
      this.selectorSignature=signature;
    }
    this.installPicker.value=this.selected??"";this.installPicker.hidden=this.entries.length<2;
    this.settingsButton.disabled=!this.selected;
  }
  buildView(entry) {
    this.body.replaceChildren();this.editors=new Set();
    const sourceCard=node(this.body,"section","","card sources-card");
    const sourceHead=node(sourceCard,"div","","card-head");
    node(sourceHead,"h2",this.t("sourcesTitle"));
    const sourceBody=node(sourceCard,"div","","card-body");
    const sourceNote=node(sourceBody,"p","","muted");
    const sourceWarning=node(sourceBody,"p","","source-warning");
    const sourceGrid=node(sourceBody,"div","","settings-phases");
    const sourceFields={};
    for(const p of PHASES) {
      const field=node(sourceGrid,"div","","mapping source-input");
      const label=this.t("phaseEntity")+" "+p.toUpperCase();
      const select=entityPicker(field,label,()=>{this.view.sourceDirty=true;this.renderSourceConfig(this.view.entry);},PICKER_WORDS[this.readLocale()],this._hass,false);
      const configured=node(field,"small");
      sourceFields[p]={select,configured};
    }
    const sourceActions=node(sourceBody,"div","","actions");
    const useOutputs=this.button(sourceActions,this.t("useOutputs"),()=>{
      const v=this.view;
      for(const p of PHASES)v.sourceFields[p].select.value=v.entry.simulator_outputs?.[p]||"";
      v.sourceDirty=true;this.renderSourceConfig(v.entry);
    });
    const saveSources=this.button(sourceActions,this.t("saveSources"),()=>this.applySources(),"primary");
    const settings=node(this.body,"section","","card settings");settings.hidden=true;
    this.settingsButton.setAttribute("aria-expanded","false");
    const sh=node(settings,"div","","card-head");
    node(sh,"h2",this.t("configTitle"));
    const sa=node(sh,"div","","actions");
    this.link(sa,this.t("native"),true);this.link(sa,this.t("add"));
    this.button(sa,this.t("close"),()=>{settings.hidden=true;this.settingsButton.setAttribute("aria-expanded","false");});
    const sb=node(settings,"div","","card-body");
    node(sb,"p",this.t("configHelp"),"muted");
    node(sb,"p",this.t("configNote"),"muted");
    const strategyBox=node(sb,"section","","mapping");
    this.buildStrategies(strategyBox,entry.id);
    const mapping=node(sb,"div","","settings-phases");
    const configHead=node(sb,"div","","heading");node(configHead,"h3",this.t("chargerConfig"));this.link(configHead,this.t("edit"));
    const configRows=node(sb,"div","","config-table");
    const limitCard=node(this.body,"section","","card sources-card");
    node(node(limitCard,"div","","card-head"),"h2",this.t("limitTitle"));
    const limitBody=node(limitCard,"div","","card-body");
    node(limitBody,"p",this.t("limitNote"),"muted");
    const limitControls=node(limitBody,"div","","limit-controls");
    const messages=PICKER_WORDS[this.readLocale()];
    const chooseMode=mode=>{
      if(!["number","entity"].includes(mode))return;
      const v=this.view;v.limitMode=mode;v.limitDirty=true;this.renderLimitConfig(v.entry);
    };
    const limitModeControl=nativeControl(limitControls,"ha-selector",{
      hass:this._hass,label:this.t("limitSource"),disabled:true,value:"number",
      selector:{button_toggle:{options:[{value:"number",label:this.t("numberMode")},{value:"entity",label:this.t("entityMode")}]}},
    },chooseMode,messages);
    const limitField=node(limitControls,"div","","source-input");
    const limitSelect=entityPicker(limitField,this.t("limitSource"),()=>{this.view.limitDirty=true;this.renderLimitConfig(this.view.entry);},messages,this._hass,false);
    const commonField=node(limitControls,"div");
    const valueRow=node(commonField,"div","","limit-value-row");
    const scales={A:1,mA:.001,kA:1000};
    const limitNumber=nativeControl(valueRow,"ha-selector",{
      hass:this._hass,label:this.t("commonLimit"),value:undefined,disabled:true,required:true,
      selector:{number:{mode:"box",min:1,max:10000,step:1,unit_of_measurement:"A"}},
    },value=>{limitNumber.value=value;this.view.numericDirty=true;this.renderLimitConfig(this.view.entry);},messages);
    limitNumber.host.classList.add("limit-number");
    const limitUnit=nativeControl(valueRow,"ha-selector",{
      hass:this._hass,label:this.t("limitUnit"),value:"A",disabled:true,
      selector:{select:{mode:"dropdown",options:["A","mA","kA"]}},
    },unit=>{
      if(!Object.hasOwn(scales,unit))return;
      const v=this.view,old=scales[v.limitUnitValue],next=scales[unit];
      if(finite(limitNumber.value))limitNumber.value=Number((limitNumber.value*old/next).toPrecision(12));
      v.limitUnitValue=unit;limitUnit.value=unit;this.renderLimitConfig(v.entry);
    },messages);
    limitUnit.host.classList.add("limit-unit");
    limitNumber.host.addEventListener("keydown",e=>{if(e.key==="Enter"&&!this.view.limitSave.disabled){e.preventDefault();this.applyLimitSource();}});
    const limitState=node(limitControls,"small");
    const limitSave=this.button(limitControls,this.t("saveLimitSource"),()=>this.applyLimitSource(),"primary");
    const metrics=node(this.body,"div","","metrics"), phaseCards={};
    for(const p of PHASES){
      const metric=node(metrics,"section","","card metric");
      const h=node(metric,"div","","heading");
      node(h,"h3",this.t("phase")+" "+p.toUpperCase());const status=node(h,"span","","status");
      const v=node(metric,"div","","metric-value");const current=node(v,"strong");const limit=node(v,"small");
      const m=node(metric,"div","","meter");const bar=node(m,"span");
      const margin=node(metric,"small");
      const editLabel=node(metric,"div","","edit-label");editLabel.textContent=this.t("threshold")+" (A)";
      const editor=this.makeEditor(metric,"limit",p,1,10000,this.t("threshold")+" "+p.toUpperCase()+" (A)");
      phaseCards[p]={metric,status,current,limit,bar,margin,editor};
    }
    const utilization=node(metrics,"section","","card metric efficiency");
    node(utilization,"h3",this.t("efficiency"));
    const efficiency=node(node(utilization,"div","","metric-value"),"strong");
    const efficiencyBar=node(node(utilization,"div","","meter"),"span");
    node(utilization,"small",this.t("efficiencyHint"));
    const grid=node(this.body,"div","","main-grid");
    const left=node(grid,"div","","left");
    const chartCard=node(left,"section","","card");
    const chartHead=node(chartCard,"div","","card-head");
    const ch=node(chartHead,"div");node(ch,"h2",this.t("history"));node(ch,"small",this.t("historyNote"));
    const rangeBox=node(chartHead,"label","","history-range");
    node(rangeBox,"small",this.t("historyWindow"));
    const range=node(rangeBox,"input");range.type="number";range.min="1";range.max="360";range.step="1";range.required=true;
    range.setAttribute("aria-label",this.t("historyWindow"));range.value=this.minutes;
    range.onchange=()=>{if(!range.checkValidity()){range.value=this.minutes;return;}this.minutes=range.valueAsNumber;this.renderCharts(this.view.entry);};
    const cb=node(chartCard,"div","","card-body");
    const legend=node(cb,"div","","legend");
    for(const [key,cls] of [["total",""],["threshold","limit"],["other","other"]]){
      const l=node(legend,"span");node(l,"i","",cls);node(l,"span",this.t(key));
    } node(legend,"span",this.t("colors"));
    const graphs=node(cb,"div","","graphs"), graphViews={};
    for(const p of PHASES){
      const graph=node(graphs,"div","","graph");
      const gh=node(graph,"div","","heading");node(gh,"h3",p.toUpperCase());
      const image=svgNode(graph,"svg",{class:"graph-svg",viewBox:"0 0 780 165",role:"img","aria-label":this.t("history")+" "+p.toUpperCase()});
      const tooltip=node(graph,"div","","tooltip");const status=node(graph,"small","","graph-status");
      graphViews[p]={image,status,tooltip};
    }
    const tableCard=node(left,"section","","card");
    const th=node(tableCard,"div","","card-head");node(th,"h2",this.t("chargers"));const stationCount=node(th,"small");
    const scroll=node(tableCard,"div","","scroll");
    const table=node(scroll,"table");table.setAttribute("aria-label",this.t("chargers"));
    const hr=node(node(table,"thead"),"tr");
    for(const label of [this.t("charger"),this.t("status"),this.t("initial")+" (A)",this.t("setpoint")+" (A)","L1 (A)","L2 (A)","L3 (A)",this.t("command")+" (A)"]){const th=node(hr,"th",label);th.scope="col";}
    const body=node(table,"tbody");
    const empty=node(tableCard,"p",this.t("none"),"empty");
    const audit=node(grid,"aside","","card audit");
    const ah=node(audit,"div","","card-head");node(ah,"h2",this.t("audit"));const eventCount=node(ah,"small");
    const filter=node(audit,"label","","audit-filter");const detailed=node(filter,"input");detailed.type="checkbox";
    node(filter,"span",this.t("details"));detailed.onchange=()=>this.renderAudit(this.view.entry,true);
    const auditList=node(audit,"div","","audit-list");
    this.view={id:entry.id,entry,settings,mapping,configRows,phaseCards,efficiency,efficiencyBar,utilization,graphViews,body,empty,stationCount,
      sourceNote,sourceWarning,sourceFields,useOutputs,saveSources,sourceDirty:false,
      limitSelect,limitState,limitSave,limitDirty:false,limitMode:null,numericDirty:false,limitUnitValue:"A",
      limitModeControl,limitField,commonField,limitNumber,limitUnit,
      rows:new Map(),eventCount,detailed,auditList};
  }
  render(entry) {
    if(!this.view||this.view.id!==entry.id)this.buildView(entry);
    const v=this.view;v.entry=entry;v.colors=chargerColors(entry.rows);
    this.installationName.textContent=entry.name;
    this.installationType.textContent=this.t(entry.simulated?"simulated":"physical");
    this.installationType.classList.toggle("simulated",entry.simulated);
    for(const p of PHASES){
      const card=v.phaseCards[p],total=entry[p+"_current_a"],limit=entry[p+"_threshold_a"];
      const available=finite(total)&&finite(limit)&&limit>0;
      const over=available&&total>limit;
      card.metric.classList.toggle("over",over);
      card.status.textContent=this.t(!available?"unavailable":over?"overload":"normal");
      card.status.className="status "+(!available?"":over?"bad":"good");
      card.current.textContent=this.amps(total);
      card.limit.textContent="/ "+this.amps(limit,0);
      card.bar.style.width=(available?Math.max(0,Math.min(100,total/limit*100)):0)+"%";
      card.margin.textContent=available?this.t(over?"excess":"margin")+" : "+this.amps(Math.abs(limit-total)):"—";
      this.setEditor(card.editor,limit,!!entry.limit_entity);
    }
    const rate=entry.efficiency_percent;
    v.efficiency.textContent=finite(rate)?this.fmt(rate,1)+" %":"—";
    v.efficiencyBar.style.width=(finite(rate)?Math.max(0,Math.min(100,rate)):0)+"%";
    v.utilization.classList.toggle("over",finite(rate)&&rate>100);
    this.renderRows(entry);this.renderSourceConfig(entry);this.renderLimitConfig(entry);this.renderConfig(entry);this.renderAudit(entry);this.renderCharts(entry);
  }
  createRow(c) {
    const row=node(this.view.body,"tr");
    const name=node(node(row,"td","","name"),"div","","station");
    const swatch=node(name,"i","","swatch");swatch.style.background=this.view.colors.get(c.id);
    const label=node(name,"span",c.name);
    const status=node(node(row,"td"),"span","","status");
    const initial=node(row,"td","","number");
    const sc=node(row,"td","","number setpoint");const setpoint=node(sc,"span");const delta=node(sc,"small","","delta");
    const measurements={};for(const p of PHASES)measurements[p]=node(row,"td","","number");
    const editor=this.makeEditor(node(row,"td","","live"),"setpoint",c.id,c.min_current_a??0,c.max_current_a??0,c.name+" · "+this.t("command")+" (A)");
    return {row,label,swatch,status,initial,setpoint,delta,measurements,editor};
  }
  renderRows(entry) {
    const v=this.view,ids=new Set(entry.rows.map(c=>c.id));
    for(const [id,r] of v.rows)if(!ids.has(id)){r.row.remove();this.editors.delete(r.editor);v.rows.delete(id);}
    for(const c of entry.rows){
      let r=v.rows.get(c.id);if(!r){r=this.createRow(c);v.rows.set(c.id,r);}
      r.label.textContent=c.name+(c.connection ? " ("+c.connection+")" : "");r.swatch.style.background=v.colors.get(c.id);r.row.classList.toggle("modified",c.modified);
      const unavailable=c.active===null||!finite(c.setpoint)||PHASES.some(p=>!finite(c[p+"_current_a"]));
      const key=c.pending?"waiting":c.stopped_by_module?"stopped":unavailable?"unavailable":c.modified?"modified":
        c.active&&PHASES.some(p=>c[p+"_current_a"]>0.05)?"charging":"idle";
      r.status.textContent=this.t(key);r.status.className="status "+({waiting:"info",stopped:"warn",unavailable:"bad",modified:"warn",charging:"good"}[key]||"");
      r.status.title=c.pending?this.actionName(c.pending.action)+" · "+this.target(c.pending.target):"";
      r.initial.textContent=this.fmt(c.saved_initial_current_a);
      r.setpoint.textContent=this.fmt(c.setpoint);
      const difference=finite(c.saved_initial_current_a)&&finite(c.setpoint)?c.setpoint-c.saved_initial_current_a:0;
      r.delta.textContent=Math.abs(difference)>0.05?(difference>0?"+":"−")+this.amps(Math.abs(difference)):"";
      for(const p of PHASES){r.measurements[p].textContent=this.fmt(c[p+"_current_a"]);r.measurements[p].title=c[p+"_entity"]||this.t("notConfigured");}
      this.setEditor(r.editor,c.setpoint,!!c.pending||!finite(c.min_current_a)||!finite(c.max_current_a),c.min_current_a,c.max_current_a);
    }
    v.empty.hidden=entry.rows.length>0;
    v.stationCount.textContent=entry.rows.length+" · "+entry.rows.filter(c=>c.modified).length+" "+this.t("modified").toLowerCase();
  }
  renderSourceConfig(entry) {
    const v=this.view;
    const ready=entry.backend_version===VERSION && Array.isArray(entry.source_candidates);
    const expected=entry.simulator_outputs;
    const validLink=!entry.simulated || (expected && PHASES.every(p=>expected[p]));
    v.sourceNote.textContent=this.t(entry.simulated?"linkedNote":"sourcesNote");
    v.sourceWarning.textContent=!ready?this.t("sourceVersion"):!validLink?this.t("simulator_missing"):"";
    v.useOutputs.hidden=!entry.simulated;
    v.useOutputs.disabled=!ready||!validLink||!!this.applying;
    const signature=JSON.stringify([entry.phase_entities,expected,entry.source_candidates,entry.backend_version]);
    if(v.sourceSignature!==signature&&!v.sourceDirty) {
      v.sourceSignature=signature;
      for(const p of PHASES) {
        const f=v.sourceFields[p], actual=entry.phase_entities?.[p]||"";
        f.select.value=actual;
      }
    }
    for(const p of PHASES) {
      const field=v.sourceFields[p];
      field.select.setOptions(entry.simulated?[expected?.[p]]:(entry.source_candidates||[]),this._hass,false);
      field.select.disabled=!ready||!validLink||!!this.applying;
      field.configured.textContent=this.t("configured")+": "+(entry.phase_entities?.[p]||this.t("notConfigured"));
    }
    const valid=PHASES.every(p=>v.sourceFields[p].select.value&&(!entry.simulated||v.sourceFields[p].select.value===expected?.[p]));
    v.saveSources.disabled=!ready||!validLink||!v.sourceDirty||!valid||!!this.applying;
  }
  async applySources() {
    const v=this.view;
    if(this.applying||v.saveSources.disabled)return;
    const sources=Object.fromEntries(PHASES.map(p=>[p,v.sourceFields[p].select.value]));
    this.applying=true;this.installPicker.disabled=true;this.generation++;this.setNotice("");
    this.renderSourceConfig(v.entry);
    for(const ed of this.editors)this.syncEditor(ed);
    try {
      await this._hass.callWS({type:DOMAIN+"/configure_sources",entry:v.id,sources});
      v.sourceDirty=false;v.sourceSignature=null;this.setNotice(this.t("sourceSaved"));
    } catch(error) {
      this.setNotice(this.words[error.code]||error.message||this.t("invalid"),true);
    } finally {
      this.applying=false;this.installPicker.disabled=false;
      this.renderSourceConfig(v.entry);
      this.refresh();for(const ed of this.editors)this.syncEditor(ed);
    }
  }
  renderLimitConfig(entry) {
    const v=this.view;
    const ready=entry.backend_version===VERSION&&Array.isArray(entry.limit_candidates);
    const signature=JSON.stringify(entry.limit_entity||null);
    if(v.limitSignature!==signature&&!v.limitDirty&&!v.numericDirty){
      v.limitSignature=signature;v.limitMode=entry.limit_entity?"entity":"number";
      v.limitSelect.value=entry.limit_entity||"";
    }
    const mode=v.limitMode||"number",numeric=mode==="number",busy=!ready||this.applying;
    v.limitModeControl.setProps({hass:this._hass,value:mode,disabled:busy});
    v.limitField.hidden=numeric;v.commonField.hidden=!numeric;
    v.limitSelect.setOptions(entry.limit_candidates||[],this._hass,false);
    v.limitSelect.disabled=busy||numeric;
    const fixed=entry.fixed_limits_a||(!entry.limit_entity?Object.fromEntries(PHASES.map(p=>[p,entry[p+"_threshold_a"]])):{});
    const limits=PHASES.map(p=>fixed[p]);
    const common=limits.every(x=>finite(x)&&x===limits[0])?limits[0]:null;
    const scale={A:1,mA:.001,kA:1000}[v.limitUnit.value];
    if(v.numericSelectorUnit!==v.limitUnit.value){
      v.numericSelectorUnit=v.limitUnit.value;
      v.limitNumber.setProps({selector:{number:{mode:"box",min:1/scale,max:10000/scale,step:1/scale,unit_of_measurement:v.limitUnit.value}}});
    }
    if(!v.numericDirty)v.limitNumber.value=finite(common)?Number((common/scale).toPrecision(12)):undefined;
    v.limitNumber.setProps({hass:this._hass,disabled:busy,helper:finite(common)?"":this.t("limitMixed")});
    v.limitUnit.setProps({hass:this._hass,disabled:busy});
    const value=Number((v.limitNumber.value*scale).toPrecision(12));
    const valid=finite(value)&&value>=1&&value<=10000&&Number.isInteger(value);
    const numberChanged=v.numericDirty&&valid&&(!finite(common)||value!==common);
    v.limitSave.textContent=numeric?this.t("apply"):this.t("saveLimitSource");
    v.limitSave.disabled=busy||(numeric
      ? (v.numericDirty&&!valid)||(!entry.limit_entity&&!numberChanged)
      : !v.limitSelect.value||v.limitSelect.value===entry.limit_entity||!(entry.limit_candidates||[]).includes(v.limitSelect.value));
    v.limitState.textContent=entry.limit_entity
      ? (PHASES.every(p=>finite(entry[p+"_threshold_a"]))?this.t("entity_limit")+" "+entry.limit_entity:this.t("limit_unavailable"))
      : this.t("fixedLimit");
  }
  async applyLimitSource() {
    const v=this.view;
    if(this.applying||v.limitSave.disabled)return;
    const numeric=v.limitMode==="number";
    const entity=numeric?null:v.limitSelect.value;
    const value=Number((v.limitNumber.value*{A:1,mA:.001,kA:1000}[v.limitUnit.value]).toPrecision(12));
    const command=numeric&&!v.entry.limit_entity
      ? {type:DOMAIN+"/manual",entry:v.id,kind:"limit",target:"all",value}
      : {type:DOMAIN+"/configure_limit_source",entry:v.id,entity,...(numeric&&v.numericDirty?{fixed_value_a:value}:{})};
    this.applying=true;this.installPicker.disabled=true;this.generation++;this.setNotice("");
    this.renderLimitConfig(v.entry);
    for(const ed of this.editors)this.syncEditor(ed);
    try {
      await this._hass.callWS(command);
      v.limitDirty=false;v.numericDirty=false;v.limitSignature=null;
      this.setNotice(this.t(command.type.endsWith("/manual")?"savedLimit":"sourceSaved"));
    } catch(error) {
      this.setNotice(this.words[error.code]||error.message||this.t("invalid"),true);
    } finally {
      this.applying=false;this.installPicker.disabled=false;
      this.renderLimitConfig(v.entry);this.refresh();for(const ed of this.editors)this.syncEditor(ed);
    }
  }
  renderConfig(entry) {
    const v=this.view;
    const signature=JSON.stringify([entry.phase_entities,PHASES.map(p=>entry[p+"_threshold_a"]),
      entry.rows.map(c=>[c.id,c.name,c.min_current_a,c.max_current_a,c.setpoint_entity,c.control_entity,c.start_value,c.stop_value,...PHASES.map(p=>c[p+"_entity"])])]);
    if(v.configSignature===signature)return;v.configSignature=signature;v.mapping.replaceChildren();v.configRows.replaceChildren();
    for(const p of PHASES){
      const m=node(v.mapping,"div","","mapping");
      node(m,"strong",p.toUpperCase()+" · "+this.amps(entry[p+"_threshold_a"]));
      node(m,"small",this.t("phaseEntity"));node(m,"code",entry.phase_entities?.[p]||this.t("notConfigured"),"mapping-value");
    }
    const table=node(v.configRows,"table"), head=node(node(table,"thead"),"tr");
    for(const label of [this.t("charger"),"L1","L2","L3",this.t("setpoint"),this.t("control"),this.t("bounds")])node(head,"th",label);
    const body=node(table,"tbody");
    for(const c of entry.rows){
      const row=node(body,"tr");node(row,"td",c.name);
      for(const p of PHASES)node(node(row,"td"),"code",c[p+"_entity"]||this.t("notConfigured"));
      node(node(row,"td"),"code",c.setpoint_entity||"—");
      const control=node(row,"td");node(control,"code",c.control_entity||"—");
      node(control,"small",this.t("start")+": "+(c.start_value??"—")+" · "+this.t("stop")+": "+(c.stop_value??"—"),"mapping-value");
      node(row,"td",this.amps(c.min_current_a)+" – "+this.amps(c.max_current_a));
    }
  }
  renderCharts(entry,force=false) {
    if(!this.view||this.view.id!==entry.id)return;
    const cache=this.historyByEntry.get(entry.id);
    const signature=JSON.stringify([cache?.stream,cache?.seq,this.minutes,entry.rows.map(c=>c.id)]);
    if(!force&&this.view.graphSignature===signature)return;this.view.graphSignature=signature;
    const points=cache?.points||[],end=points.at(-1)?.time??Date.now(),start=end-this.minutes*60000;
    const visible=points.filter(p=>p.time>=start);
    const ids=entry.rows.map(c=>c.id);
    PHASES.forEach((phase,index)=>this.drawGraph(this.view.graphViews[phase],graphData(visible,ids,index),entry.rows,start,end));
  }
  drawGraph(view,points,rows,start,end) {
    const svg=view.image;svg.replaceChildren();
    const width=Math.max(230,Math.round(svg.clientWidth||780));
    svg.setAttribute("viewBox","0 0 "+width+" 155");
    const left=43,right=width-10,top=11,bottom=126;
    const ids=rows.map(c=>c.id);
    const max=Math.max(1,...points.flatMap(p=>[p.total,p.limit,p.sum].filter(finite)));
    const min=Math.min(0,...points.map(p=>p.total).filter(finite));
    const span=max-min;const step=Math.max(1,Math.pow(10,Math.floor(Math.log10(span/4))));
    const tick=Math.ceil(span/4/step)*step;
    const low=Math.floor(min/tick)*tick,high=Math.max(low+tick,Math.ceil(max/tick)*tick);
    const x=t=>left+(t-start)/(Math.max(1,end-start))*(right-left);
    const y=n=>bottom-(n-low)/(high-low)*(bottom-top);
    for(let n=low;n<=high+tick*.0001;n+=tick){
      svgNode(svg,"line",{class:"grid",x1:left,x2:right,y1:y(n),y2:y(n)});
      svgNode(svg,"text",{x:left-6,y:y(n)+4,"text-anchor":"end"},this.fmt(n,0));
    }
    svgNode(svg,"text",{x:5,y:11},"A");
    const divisions=width<480?2:4;
    for(let i=0;i<=divisions;i++){
      const time=start+(end-start)*i/divisions,pos=x(time);
      svgNode(svg,"text",{x:pos,y:146,"text-anchor":i===0?"start":i===divisions?"end":"middle"},this.time(time));
    }
    const area=(segments,color,cls="area")=>{
      for(const segment of segments){
        if(segment.length<2)continue;
        const upper=segment.map((p,i)=>(i?"L":"M")+x(p.time)+" "+y(p.value[1])).join(" ");
        const lower=segment.slice().reverse().map(p=>"L"+x(p.time)+" "+y(p.value[0])).join(" ");
        svgNode(svg,"path",{class:cls,d:upper+" "+lower+" Z",...(color?{fill:color}:{})});
      }
    };
    for(const id of ids)area(seriesSegments(points,p=>p.stack?.[id]??null),this.view.colors.get(id));
    area(seriesSegments(points,p=>p.other),null,"area other");
    for(const [key,cls,stepped] of [["total","total",false],["limit","limit",true]]){
      for(const segment of seriesSegments(points,p=>p[key])){
        if(segment.length===1){const p=segment[0];svgNode(svg,"circle",{class:cls,cx:x(p.time),cy:y(p.value),r:3});}
        else svgNode(svg,"path",{class:cls,d:linePath(segment,x,y,stepped)});
      }
    }
    const gaps=points.some(p=>p.total===null||p.limit===null||p.stack===null);
    view.status.textContent=points.length<2?this.t("collecting"):gaps?this.t("dataGap"):"";
    const hint=p=>p?this.time(p.time,true)+" · "+this.t("total")+" "+this.amps(p.total)+" · "+this.t("threshold")+" "+this.amps(p.limit):
      this.t("noHistory");
    view.tooltip.textContent=hint(points.at(-1));
    svg.onpointermove=event=>{
      if(!points.length)return;
      // getScreenCTM accounts for the viewBox's aspect ratio and letterboxing.
      const matrix=svg.getScreenCTM();if(!matrix)return;
      const pos=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse());
      const t=start+Math.max(0,Math.min(1,(pos.x-left)/(right-left)))*(end-start);
      const p=points.reduce((best,p)=>Math.abs(p.time-t)<Math.abs(best.time-t)?p:best,points[0]);
      const amps=low+(bottom-pos.y)/(bottom-top)*(high-low);
      const charger=rows.find(c=>{
        const bounds=p.stack?.[c.id];return bounds&&bounds[1]>bounds[0]&&amps>=bounds[0]&&amps<=bounds[1];
      });
      const contribution=charger?p.stack[charger.id][1]-p.stack[charger.id][0]:null;
      view.tooltip.textContent=hint(p)+(charger?" · "+charger.name+" : "+this.amps(contribution):
        p.other&&amps>=p.other[0]&&amps<=p.other[1]?" · "+this.t("other")+" : "+this.amps(p.other[1]-p.other[0]):"");
    };
    svg.onpointerleave=()=>{view.tooltip.textContent=hint(points.at(-1));};
  }
  actionName(action){return this.t(action==="start"?"startAction":action==="stop"?"stopAction":action||"unknown");}
  target(value){return finite(value)?this.amps(value):String(value??"—");}
  eventInfo(event) {
    const k=event.event, name=event.charger||"";
    const perPhase=(data)=>PHASES.filter(p=>finite(data?.[p])).map(p=>p.toUpperCase()+" "+this.amps(data[p])).join(" · ");
    const transition=(before,after,delta)=>this.target(before)+" → "+this.target(after)+
      (finite(delta)?" ["+(delta>0?"+":"")+(delta<0?"-":"")+this.amps(Math.abs(delta))+"]":"");
    const commandLine=(e,showAction=true)=>(e.charger||"")+": "+(showAction?this.actionName(e.action)+" ":"")+
      (finite(e.before_a)&&finite(e.target)&&finite(e.delta_a)?transition(e.before_a,e.target,e.delta_a):"→ "+this.target(e.target));
    const action=this.actionName(event.action),t=this.target(event.target);
    if(["overload","overload_persists","anticipated_overload"].includes(k))return {key:k==="overload"?"overloadEvent":k,color:k==="anticipated_overload"?"warn":"bad",body:PHASES.filter(p=>event.excess?.[p]>0).map(p=>p.toUpperCase()+" : "+this.amps(event.total?.[p])+" / "+this.amps(event.limits?.[p])+" (+"+this.amps(event.excess[p])+")")};
    if(k==="overload_cleared")return {key:k,color:"good",body:[perPhase(event.totals)]};
    if(k==="manual_limit")return {key:k,color:"info",body:[String(event.phase||"").toUpperCase()+" : "+(event.phase==="all"?this.target(event.target):transition(event.previous,event.target))]};
    if(k==="limit_unavailable"||k==="limit_available")return {key:k,color:k==="limit_unavailable"?"warn":"good",body:[event.entity||""]};
    if(k==="manual_setpoint")return {key:k,color:"info",body:[name+" · "+transition(event.previous,event.target)]};
    if(k==="command")return {key:"commandEvent",color:event.action==="stop"||event.action==="reduce"?"warn":"info",body:[commandLine(event)]};
    if(k==="acknowledged"||k==="entity_confirmed"||k==="command_superseded")return {key:k,color:k==="acknowledged"?"good":"info",body:[commandLine(event)]};
    if(k==="reduction_policy_error")return {key:k,color:"bad",body:[event.message]};
    if(k==="command_error")return {key:k,color:"bad",body:[commandLine(event),event.message]};
    if(k==="ack_timeout")return {key:k,color:"bad",body:[commandLine(event),event.reason?this.t(event.reason):"",finite(event.delay_seconds)?this.fmt(event.delay_seconds,1)+" "+this.t("second"):"",
      finite(event.observed_setpoint)?this.t("observed")+" : "+this.amps(event.observed_setpoint):"",
      event.measured?this.t("measured")+" : "+perPhase(event.measured):"",event.service_error||""]};
    if(k==="calculation_start")return {key:k,color:"info",body:[this.t("excess")+" : "+perPhase(event.excess)]};
    if(k==="calculation_result"){
      const actions=event.actions||Object.entries(event.targets||{}).map(([charger,target])=>({charger,target}));
      const remaining=Object.values(event.remaining||{}).some(v=>v>0.05);
      return {key:k,color:remaining?"warn":"info",body:[actions.length+" "+this.t("chargers").toLowerCase()],
        detail:[...actions.map(e=>commandLine(e,e.action==="stop")),this.t("remaining")+" : "+perPhase(event.remaining)]};
    }
    if(k==="residual_overload")return {key:k,color:"bad",body:[this.t(event.reason),perPhase(event.remaining)]};
    if(k==="calculation_step")return {key:k,color:"info",body:[name+" · "+transition(event.before_a,event.after_a),(event.phases||[]).map(p=>p.toUpperCase()).join(", ")]};
    if(k==="physical_progress")return {key:k,color:"info",body:[name+" · "+perPhase(event.currents)]};
    if(k==="error")return {key:k,color:"bad",body:[event.message||""]};
    return {key:"unknown",color:"info",body:[String(k)]};
  }
  renderAudit(entry,force=false) {
    const v=this.view;
    const operational=entry.operational_events||[];
    const raw=entry.recent_regulation_events||[];
    const all=v.detailed.checked?[...new Map([...operational,...raw].map(e=>[e.seq??JSON.stringify(e),e])).values()]:operational;
    // Oldest first: read detection, corrective plan, command, confirmation.
    const audit=all.slice().sort((a,b)=>finite(a.seq)&&finite(b.seq)?a.seq-b.seq:String(a.time).localeCompare(String(b.time)));
    const signature=JSON.stringify(audit);if(!force&&v.auditSignature===signature)return;v.auditSignature=signature;
    const open=new Set([...v.auditList.querySelectorAll("details[open]")].map(d=>d.dataset.key));
    const scrollTop=v.auditList.scrollTop;const following=v.auditList.scrollHeight-v.auditList.clientHeight-scrollTop<20;v.auditList.replaceChildren();
    v.eventCount.textContent=String(audit.length);
    if(!audit.length){node(v.auditList,"p",this.t("emptyAudit"),"empty");return;}
    audit.forEach((event,i)=>{
      const info=this.eventInfo(event),item=node(v.auditList,"article","","event");
      const head=node(item,"div","","event-top");node(head,"span",this.t(info.key),"event-title "+info.color);
      const time=node(head,"time",this.time(event.time,true));time.dateTime=event.time||"";
      time.title=(event.time||"")+(finite(event.seq)?" · "+this.t("sequence")+" "+event.seq:"");
      const body=node(item,"div","","event-body");
      for(const line of info.body.filter(Boolean))node(body,"div",line);
      if(info.detail?.length){const d=node(body,"details");d.dataset.key=String(event.seq??event.time)+event.event;d.open=open.has(d.dataset.key);
        node(d,"summary",this.t("operation"));for(const line of info.detail.filter(Boolean))node(d,"div",line);}
    });
    v.auditList.scrollTop=following?v.auditList.scrollHeight:scrollTop;
  }
}
if(!customElements.get("ev-load-manager-panel"))customElements.define("ev-load-manager-panel",Dashboard);
