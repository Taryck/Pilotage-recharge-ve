# Pilotage de recharge VE — EV Load Manager

Intégration personnalisée Home Assistant (HACS) pour répartir le courant disponible entre plusieurs bornes de recharge, sur une installation monophasée ou triphasée.

**Version 0.5.8 : stratégie de délestage modulaire, consignes entières, reprise accélérée et isolation renforcée.**

> Cette intégration vise à limiter les dépassements de courant mesurés, mais **ne remplace pas un disjoncteur, ni une protection électrique réglementaire ou un délesteur certifié**. En cas de panne, redémarrage ou indisponibilité de Home Assistant, aucune régulation n'est garantie.

## Installation HACS

1. HACS → Dépôts personnalisés → ajouter `https://github.com/Taryck/Pilotage-recharge-ve` de type **Intégration**.
2. Télécharger ou mettre à jour, puis redémarrer Home Assistant.
3. Paramètres → Appareils et services → **Gestion de recharge VE**.
4. Configurer l'installation, puis ajouter chaque borne comme sous-entrée.

Les configurations manuelles et les configurations importées depuis le simulateur sont indépendantes. Une configuration de test ne modifie pas les compteurs ou les bornes physiques.

## Version 0.5.8 — Consignes entières et reprise optimisée

- Toutes les commandes de consigne sont en ampères entiers (pas de 1 A), y
  compris en simulation. Les mesures conservent leurs décimales.
- Équilibrer d'abord les intensités des bornes sur les phases en surcharge.
  À égalité, réduire celle qui soulage le plus de phases ; s'il y a encore
  égalité, préférer une borne monophasée pour préserver les autres phases.
  À la reprise, utiliser en priorité les consignes les plus faibles et, à
  égalité, les monophasées pour exploiter la capacité disponible.
- Stratégie de réduction modulaire et personnalisable : API JSON v1, fichier
  Jinja local optionnel et validation du plan avant les commandes.
- Après stabilisation, utiliser la marge disponible jusqu'à 80 % de la limite
  de la phase la plus contraignante, puis augmenter progressivement par pas
  de 4 A maximum. Les hausses restent plafonnées par la demande, les limites
  matérielles et la réserve de sécurité. Les bornes arrêtées par le pilotage
  gardent la priorité de redémarrage lorsque leur minimum est disponible.
- Le tableau indique les phases effectivement mesurées (Tri, L1, L2, L3) ;
  aucun raccordement n'est inventé pour une borne sans mesure significative.
- Isolation renforcée : les trois sources, consignes et commandes importées
  doivent appartenir au parking virtuel lié dans le registre HA. Vérification
  répétée avant toute commande ; les imports forgés sont refusés. Les flux
  et paramètres rejettent les valeurs numériques non finies.
- Les interfaces de modification et de diagnostic restent réservées aux
  administrateurs. Les workflows de test utilisent des actions GitHub
  épinglées à un commit et des permissions en lecture seule. La revue de code
  et les tests ne remplacent pas une validation électrique ni un audit
  d'intrusion complet. Les diagnostics peuvent contenir des mesures privées.

Mettre à jour avec Charging Station Simulator 0.4.6 pour cette version du
parking simulé.

## Version 0.5.7 — Télémétrie allégée

- Avec **Charging Station Simulator 0.4.5**, le gestionnaire lit les mesures
  du parking simulé en mémoire et reçoit son signal interne de mise à jour
  toutes les 0,5 s. La cadence des publications des capteurs HA (par défaut
  30 s ou à réception de la mesure de la source réelle) n'affecte donc pas
  la régulation, la confirmation physique des commandes ou le dashboard.
- Cette lecture est strictement limitée au parking importé et aux entités
  de ce parking. Les installations physiques et les anciens simulateurs
  continuent à utiliser les entités HA.
- Le journal reste dans le dashboard, le diagnostic et le Logbook.
  Les attributs volumineux et volatils du capteur d'état d'installation
  (journal répliqué et commandes en attente) et les duplications de
  mesures par borne sont exclus de Recorder, sans effacer l'historique
  existant.

## Version 0.5.6 — Optimisation de la capacité

- Délestage : priorité aux triphasées avant les monophasées ; restauration
  en priorité des monophasées. Les arrêts restent possibles si les baisses
  ne suffisent pas.
- Marge de régulation et de reprise en simulation de 0,7 A : cible nominale
  59,3 A pour un seuil de 60 A, lorsque la demande le permet. Avec le simulateur
  0.4.4, la consigne est réglable par dixièmes d'ampère. Sur une installation
  réelle, les commandes restent au pas de 1 A. Les fluctuations de mesure,
  rampes et minima matériels peuvent modifier les intensités instantanées.
- Reprise progressive : une augmentation de 4 A maximum par phase et par
  tranche de 10 s, après la stabilisation de 15 s. Plusieurs phases indépendantes
  peuvent reprendre ensemble. Une session terminée ne réserve plus de courant
  et n'est pas redémarrée automatiquement.
- Durée de visualisation (en minutes), 120 par défaut, de 1 à 360.
- Taux d'efficacité : somme des courants mesurés / somme des limites × 100,
  avec une décimale. Indisponible si une mesure ou une limite manque.

## Version 0.5.5 — Stabilisation du pilotage

- Anticipation des rampes pour les parkings simulés 0.4.3 : la demande VE, les
  phases et la cible physique sont lues dans les attributs des entités de consigne.
  Les installations réelles continuent à utiliser leurs mesures HA.
- Plan complet, y compris les arrêts nécessaires après épuisement des réductions.
  Un excès résiduel indique que la capacité disponible ne suffit pas ou que
  certaines commandes restent en attente.
- Confirmation de la consigne HA puis vérification du plafond physique
  réellement demandé, et non de la différence entre les anciennes consignes.
- Après au moins 15 s stables, une seule action de reprise toutes les 10 s
  au maximum ; marge de 3 A après la reprise sur les phases utilisées.
- Journal chronologique, consigne avant/après, différence signée et motif de
  non-confirmation ; un dépassement par épisode, rappel après 30 s s'il persiste.
- Le bouton **Télécharger le diagnostic** exporte au format JSON les mesures,
  seuils, historique (30 min), commandes, confirmations, plans détaillés
  (4 000 derniers événements) et snapshots de l'installation. Réservé aux
  administrateurs. Le fichier contient les noms et identifiants des entités ;
  vérifier son contenu avant de le partager.

## Version 0.5.4 — Recherche des entités d’intensité

Les sélecteurs des trois phases et de la limite utilisent
`ha-entity-picker` (contrôle natif Home Assistant) avec une recherche
par nom convivial ou identifiant (et, si disponibles, appareil et zone).
Seules les entités d'intensité (A, mA ou kA) sont proposées, y compris dans
les formulaires natifs. Pour un parking lié, le choix reste limité aux
sorties correspondantes du simulateur.
Les contrôles natifs sont chargés à la demande depuis le frontend installé
(sans CDN). En cas d’échec de chargement, le panneau indique d’utiliser
Paramétrage. Le workflow teste aussi la recherche avec 500 capteurs dans
un navigateur connecté à Home Assistant Core.

Le choix Nombre / Entité, la saisie de la valeur et l’unité utilisent également
les sélecteurs HA natifs (`ha-selector`).

## Version 0.5.3 — Sources de courant

Le bloc **Sources de courant** du panneau Pilotage VE permet de sélectionner
et enregistrer les trois capteurs du courant total de l'installation, sans
recréer ses bornes. Le formulaire natif reste disponible via la roue dentée
du hub (et non celle d'une borne), dans Appareils et services.

Pour une installation liée à un parking simulé, cliquer sur **Utiliser les
sorties du simulateur**, puis enregistrer. Les trois entités totales sont
résolues dans le registre d'entités HA, même en cas de renommage. Une
configuration liée refuse d'autres capteurs en entrée : les capteurs
LiXee sont à sélectionner dans Simulation VE, pas dans Pilotage VE.
La mise à jour des sources conserve les bornes, seuils et délais ; elle
recharge l'intégration. Les installations physiques restent indépendantes.

Après mise à jour HACS, redémarrer Home Assistant puis actualiser le navigateur
(Ctrl+F5) afin de charger le moteur et le panneau de la même version.

### Réglage centralisé de la limite de courant

Le bloc permanent **Limite de courant commune** est l'unique point de
paramétrage des seuils pour une installation liée au simulateur :

- **Nombre** : saisir une valeur commune (ex. 60 A) avec l’unité A par défaut,
  mA ou kA si nécessaire, puis Appliquer
  pour modifier simultanément L1/L2/L3. Les cartes des phases permettent
  toujours de différencier ces valeurs lorsqu'une installation le nécessite.
- **Entité** : choisir un capteur de courant ou un helper numérique
  (`sensor`, `number`, `input_number`) doté d’une unité d’intensité et enregistrer. La valeur (A,
  mA ou kA) devient la limite de chacune des trois phases, pas la somme
  des trois. Les valeurs fixes ne sont pas écrasées, mais leur modification
  est verrouillée tant que la source est active. Chaque changement d'état
  déclenche une nouvelle évaluation de l'automate.
- En cas de valeur indisponible, non numérique ou hors plage 0,1–10 000 A,
  les seuils sont inconnus et l'automate ne lance pas de nouvelle décision
  de correction/restauration ; aucun retour silencieux aux seuils fixes.
  Le journal signale l'indisponibilité et le retour. Les commandes déjà
  engagées et leurs acquittements sont traités normalement.
- Le retour à **Nombre** réactive les dernières valeurs fixes
  enregistrées, ou applique la nouvelle valeur saisie. Les réglages natifs permettent aussi de choisir l'entité.

Le capteur d'état de l'installation publie ses limites effectives par phase.
Le simulateur lié lit ces valeurs pour son disjoncteur virtuel ; il ne possède
plus de réglage indépendant. La modification d'une valeur fixe ou de l'état
de l'entité est prise en compte sans rechargement ; changer l'entité source
recharge l'intégration.

## Correction 0.5.2

Home Assistant charge le module puis crée dynamiquement le panneau avec `document.createElement`. En 0.5.1 le constructeur modifiait l'attribut HTML réfléchi `lang`, ce qui pouvait entraîner le rejet du composant par Chromium et un écran blanc. La langue est désormais conservée dans un champ JavaScript indépendant. Le panneau affiche également un état de chargement, les erreurs de connexion et son numéro de version.

Après la mise à jour HACS, redémarrer Home Assistant puis recharger la page (Ctrl+F5 si nécessaire) : le module JavaScript est servi avec un nouveau paramètre de version. Le test Chromium reproduit l'ordre natif de chargement : module, création dynamique, affectation des propriétés HA, insertion dans le DOM.

## Tableau de bord Pilotage VE

Le panneau **Pilotage VE** dans la barre latérale est réservé aux administrateurs Home Assistant. Il permet de choisir une installation, réelle ou simulée, sans mélanger leurs mesures et leurs commandes.

- **L1, L2, L3** : trois cartes indiquent le courant total mesuré (A), la limite (A), la marge ou le dépassement (A). Les surcharges sont signalées en rouge.
- **Historique des intensités** : trois graphiques temporels avec une couleur propre à chaque borne, empilement de leurs courants mesurés, autres consommations en gris, courbe du courant total mesuré et limite en rouge. Le survol affiche les mesures ; la durée est saisissable de 1 à 360 minutes (120 par défaut). Une mesure indisponible est représentée comme telle, jamais comme une consommation nulle.
- **Bornes pilotées** : tableau avec état, consigne initiale mémorisée, consigne actuelle et mesures L1/L2/L3 en ampères. Les consignes modifiées sont mises en évidence. Les champs et boutons permettent de modifier une consigne ou une limite sans recharger l'intégration. Une commande en attente doit être confirmée ou traitée avant d'en envoyer une nouvelle à cette borne. L'automate reste actif : il peut corriger une consigne manuelle lorsque nécessaire.
- **Journal des décisions** : colonne de droite sur grand écran (sous le tableau sur mobile), événements opérationnels récents, commandes, confirmations, erreurs et corrections. Le détail des calculs de l'automate est disponible séparément pour ne pas masquer les événements importants.
- **Paramétrage** : le bloc Sources de courant permet de modifier directement les trois entrées du gestionnaire. Le bouton Paramétrage ouvre aussi un récapitulatif des entités de chaque borne. Les boutons de configuration ouvrent la page native de l'intégration dans Home Assistant, où modifier les capteurs de phase, ajouter, reconfigurer ou supprimer une sous-entrée de borne. Les changements structurels rechargent l'intégration.
- **Langue** : interface entièrement en français ou en anglais selon la langue Home Assistant, sans libellé bilingue.

Les courants sont échantillonnés toutes les 5 secondes par le serveur, même lorsque le tableau de bord est fermé. Cet historique de 360 minutes et le journal opérationnel récent (200 événements maximum par installation) sont en mémoire : ils repartent à zéro au chargement ou rechargement. Le tableau ne reconstitue pas l'historique antérieur depuis le Recorder. Le Journal de bord Home Assistant conserve sa propre durée de rétention.

Les limites modifiées depuis le tableau de bord sont enregistrées dans le stockage de l'intégration. Une confirmation ultérieure des options natives rend leurs valeurs prioritaires. Les commandes de consigne suivent les mêmes règles et contrôles que le pilotage ; les modifier peut provoquer des corrections automatiques. Utiliser une installation simulée pour les essais.

## Configuration de l'installation

| Champ | Utilité |
|---|---|
| **Courant total L1, L2, L3** | Trois capteurs HA du courant total *réellement mesuré* sur chaque phase. Ils doivent inclure les bornes. Pour le parking simulé : trois capteurs virtuels du simulateur. |
| **Entité de limite commune (facultative)** | Source dynamique de la limite par phase ; prioritaire sur les valeurs fixes. |
| **Seuil maximal L1, L2, L3 (A)** | Courant autorisé par phase ; un dépassement est calculé indépendamment sur chaque phase : `max(0, courant_mesuré - seuil)`. |
| **Délai de confirmation de réduction (s)** | Délai maximal **sans progrès mesuré** pour une réduction. Défaut **6 s**, plage 1–120 s. La consigne HA et le plafond physique demandé doivent être confirmés (tolérance de mesure 0,4 A). Le délai est prolongé tant que le courant descend d'au moins 0,5 A, dans une limite absolue de 90 s. Une baisse de 8 A peut donc prendre plus de 6 s sans déclencher d'arrêt injustifié. Pendant ce temps, les autres bornes sont pilotées normalement. |
| **Intervalle de contrôle (s)** | Vérification périodique même sans nouveau changement d'état. Défaut **1 s**, plage 0,2–30 s. |
| **Attente après acquittement (s)** | Délai propre à chaque borne avant une **nouvelle action de reprise**, sans retarder une réduction urgente. Défaut **1 s**, plage 0–30 s. |

Il n'existe **pas de pause globale pour les baisses**. La reprise est temporisée globalement. Le délai de confirmation est propre à chaque borne. Il n'y a **aucun nouvel essai** d'une consigne refusée ou non confirmée : une fois le délai expiré, le module envoie directement la commande d'arrêt de cette borne. La simple mise à jour de la consigne HA ne suffit plus à confirmer une baisse.

Les capteurs de courant acceptent les valeurs en A, mA et kA (converties en A). Une mesure configurée mais indisponible est considérée comme invalide et non comme un zéro.

## Configuration de chaque borne

| Champ | Utilité |
|---|---|
| **Nom** | Nom descriptif de la borne. |
| **Courant L1, L2, L3** | Capteurs mesurant le courant réellement tiré par la borne sur chaque phase. Une phase non utilisée peut être laissée non configurée (0 A), mais une mesure configurée devenue indisponible reste invalide. Les bornes triphasées fonctionnant temporairement en mono sont prises en compte par leurs mesures. |
| **Courant minimal / maximal (A)** | Valeurs de consigne permises par le régulateur. Doivent correspondre au matériel. Si une borne refuse une valeur, les tentatives et l'arrêt sont appliqués. |
| **Entité de consigne** | Entité modifiable `number` ou `input_number` recevant `set_value`, par pas de 1 A. |
| **Entité de commande** | Entité `select`, `input_select`, `switch`, `input_boolean`, `number` ou `input_number` commandant marche/arrêt. |
| **Valeur de démarrage / d'arrêt** | Valeurs exactes envoyées à l'entité de commande. Exemple LocalTuya : `select.marquise_borne_charging_command` avec les valeurs réellement proposées par la liste des options. Pour un switch : `on` / `off`. |

Attention : si le minimum déclaré dans l'outil est **inférieur** au vrai minimum matériel, la borne peut refuser une réduction et le module peut finir par lui envoyer l'arrêt.

## Logique du pilotage

### 1. Surveillance par phase

Sur événement de capteur ou à chaque intervalle de contrôle, on calcule les dépassements L1, L2 et L3. Si l'un des trois courants généraux est indisponible, aucune nouvelle décision de régulation fondée sur des mesures incomplètes n'est prise.

### 2. Calcul itératif et exécution d'une vague complète

**Le calcul s'effectue intégralement avant d'envoyer une commande.**

1. Calculer l'intensité à récupérer pour chacune des phases en surcharge.
2. Repérer les bornes qui consomment sur ces phases, en respectant leur intensité minimale configurable.
3. Choisir virtuellement la borne qui **consomme le plus** sur une phase en surcharge afin de rapprocher les intensités.
4. En cas d'**égalité d'intensité**, choisir celle qui soulage le plus de phases surchargées ; à efficacité égale, préférer une monophasée. Ensuite, choisir la borne **la plus proche de sa consigne de départ mémorisée**, c'est-à-dire celle qui a été le moins réduite. Cette règle favorise une borne encore à 8 A (si son vrai minimum permet de la réduire) plutôt qu'une borne initialement à 32 A déjà descendue à 8 A.
5. Abaisser la consigne par pas entiers de 1 A (sauter les consignes sans effet physique). Ne déduire que le courant réellement plafonné sur chaque phase.
6. **Reclasser toutes les bornes** en tenant compte des valeurs projetées, puis refaire un pas virtuel de 1 A jusqu'à compenser tous les dépassements possibles.
7. Regrouper les pas virtuels : une seule consigne finale par borne. Si les baisses ne suffisent pas, ajouter les arrêts nécessaires au même plan. Sauvegarder les snapshots en un lot puis envoyer toutes les commandes sans attendre la réponse des autres.
8. Contrôler les nouvelles consignes **et les courants réellement mesurés**. En cas de non-confirmation après le délai configuré **sans progrès**, envoyer directement **l'arrêt** à la borne, **sans réessai**. Une borne qui continue effectivement à diminuer son courant n'est pas arrêtée uniquement parce qu'une grosse réduction prend plus longtemps.
9. Recalculer les dépassements réels à la vague suivante ; une réduction encore en attente est prise en compte pour éviter de soustraire deux fois les mêmes ampères.

**Exemple : trois bornes monophasées sur L1 à 16, 12 et 10 A.**

- Pour **4 A** à récupérer, le calcul virtuel passe la première borne de 16 à 12 A : **une seule commande finale 16 → 12 A**, les autres bornes ne bougent pas.
- Pour **8 A** à récupérer, le reclassement et le départage donnent **16 → 10 A**, **12 → 10 A**, et **10 A inchangé**.
- Le classement ne répartit donc pas mécaniquement −1 A sur toutes les bornes.

Les arrêts sont planifiés si les réductions jusqu'aux minima ne suffisent pas. Une surcharge impossible à résorber (consommation hors bornes, équipement indisponible ou commandes en cours) reste explicitement signalée. En simulation, le plan vise une réserve de 0,7 A sur les phases surchargées.

**Mémorisation :** la consigne initiale, la commande initiale et les courants initiaux sont sauvegardés sur disque **avant toute première réduction effective** et conservés pendant les vagues successives.

### 2 bis. Personnaliser la stratégie de réduction

Le contrôleur Home Assistant ne dépend pas d'une stratégie particulière.
`planner.py` est le moteur pur et testable : il reçoit les mesures et les
contraintes, valide les propositions et construit le plan final.
`reduction_policy.py` permet d'utiliser un modèle Jinja sans modifier
l'intégration ni les fichiers installés par HACS.

1. Copier l'[exemple Jinja](custom_components/ev_load_manager/examples/reduction.jinja)
   dans le répertoire de configuration HA sous le nom
   `/config/ev_load_manager_reduction.jinja` (par exemple avec File editor).
2. Modifier le fichier selon la stratégie souhaitée.
3. Recharger l'intégration Gestion de recharge VE. Le fichier est lu à ce
   moment, pas à chaque mesure. Le même fichier reçoit les identifiants de
   toutes les installations et peut choisir une stratégie par installation.
4. Pour revenir au comportement standard, supprimer ce fichier et recharger.

**Contrat d'entrée v1** (valeurs en A ; `null` signifie indisponible ou
non mémorisé) :

| Variable | Contenu |
|---|---|
| `api_version` | 1 |
| `installation` | `id`, `name`, `simulated` |
| `phases.l1`, `phases.l2`, `phases.l3` | `measured_a`, `projected_a`, `limit_a` (limite dure), `target_a` (avec réserve), `reduce_a`, `available_a` (écarts positifs au target) |
| `chargers` | Liste exhaustive des bornes, même arrêtées ou indisponibles |

Chaque borne contient :

| Champ | Signification |
|---|---|
| `id`, `name` | Identifiant stable de sous-entrée HA et libellé |
| `currents_a` | Trois courants mesurés (L1, L2, L3) |
| `projected_a` | Courants anticipés, tenant compte des commandes déjà envoyées |
| `phases` | Phases qui consomment selon la prévision |
| `setpoint_a`, `memorized_a` | Consigne courante et consigne de référence sauvegardée |
| `min_a`, `max_a` | Bornes matérielles entières |
| `active`, `editable` | Borne active et autorisée à être réduite |
| `pending` | Commande en cours (`action`, `target`) ou null |

**Sortie :** un objet JSON dont chaque clé est un identifiant de borne,
et chaque valeur sa **nouvelle consigne entière**. Exemple :
`{"id_borne_1": 12, "id_borne_2": 14}`. Ne pas inclure les bornes
inchangées. `{}` laisse le moteur équilibré résoudre le dépassement.

Le modèle est appelé uniquement lors du délestage. Il ne peut ni augmenter
une consigne, ni choisir une entité HA, ni exécuter des services. Une
proposition partielle est complétée par la stratégie standard ; les
arrêts de dernier recours, la cadence de reprise, la mémoire et les
confirmations restent gérés par le contrôleur. Toute proposition invalide
est rejetée intégralement, avec retour automatique à la stratégie standard
et événement dans le journal. Le modèle Jinja s'exécute sans API HA dans
un environnement isolé, avec un budget d'attente de 250 ms ; les fichiers
et résultats sont bornés en taille. Le modèle est du code de configuration
réservé à un administrateur de confiance, pas du code à recevoir d'un tiers :
un modèle volontairement gourmand peut encore consommer des ressources.
Une erreur désactive le modèle jusqu'au prochain rechargement.

Pour une stratégie Python avancée, le point d'extension pur est
`reduction_context(...)` et le paramètre `proposal` de
`plan_reductions(...)`. Aucune dépendance à Home Assistant n'est nécessaire
pour les tests du moteur.

### 3. Restauration progressive

Après 15 s de stabilité, avec les commandes de délestage confirmées, le contrôleur autorise **une action de reprise par phase toutes les 10 s** au plus. Si une marge importante existe, une hausse peut porter le courant total à 80 % de la limite sur la phase la plus contraignante ; ensuite les hausses sont limitées à 4 A. La réserve de 0,7 A reste applicable. La reprise favorise les consignes les plus faibles ; à égalité, les monophasées utilisent en priorité les marges indépendantes. Un dépassement anticipé interrompt la reprise ; une phase mesurée au-dessus de la limite ne reçoit aucune hausse.

Les bornes **arrêtées par le module** sont considérées en priorité pour un redémarrage avant les autres augmentations, sous réserve de marge pour leur courant minimal. La consigne est d'abord préparée à ce minimum. Une borne terminée n'est pas redémarrée.

La restauration ne dépasse ni la consigne initiale mémorisée ni le nouveau maximum configuré. Le snapshot est supprimé lorsque la cible restaurable `min(consigne_initiale, nouveau_maximum)` est atteinte, même si le maximum a été réduit entre-temps.

### 4. Fin de recharge : suppression de la valeur initiale

**Les bornes inactives ne réservent pas leur consigne : seules les mesures résiduelles de rampe sont comptées. Une session simulée terminée efface son snapshot, même si précédemment arrêtée par le module. Une borne active à 0 A sans commande en attente ni rampe prévue peut perdre son ancien snapshot.** Il n'y a plus de recharge à restaurer. L'état absent d'une phase non configurée vaut 0 A ; une phase configurée mais indisponible ne déclenche pas cette suppression.

Exception temporaire : une borne que le module vient lui-même de redémarrer peut rester à 0 A pendant sa rampe physique de reprise ; une courte fenêtre de grâce évite d'effacer son état immédiatement. Une borne volontairement arrêtée et non arrêtée par le module perd également son snapshot.

### 5. Diagnostic et erreurs

Une exception dans le contrôleur est journalisée et fait apparaître une **notification persistante Home Assistant** ; les cycles suivants peuvent reprendre. Les pertes de mesures ou l'absence d'acquittement sont surveillées séparément par borne.

Le stockage `.storage/ev_load_manager_<entry_id>` est contrôlé à la lecture. Un contenu anormal empêche le chargement de l'intégration, afin de ne **pas perdre silencieusement** les consignes mémorisées.

Un capteur d'installation expose les courants, seuils et dépassements. Chaque borne dispose de capteurs d'état et de mémorisation. Les états techniques sont stables (`normal`, `overload`, `unavailable`, `monitoring`) et les libellés sont traduits en français/anglais.

## Utilisation avec Charging Station Simulator

1. Installer [Charging Station Simulator](https://github.com/Taryck/Charging-Station-Simulator).
2. Dans les options du simulateur, choisir **Synchroniser avec Pilotage recharge VE**.
3. Vérifier les trois capteurs de courant virtuels, les seuils et les bornes à ajouter.
4. Confirmer pour créer ou actualiser **uniquement l'installation de test**.
5. Ouvrir Pilotage VE → Sources de courant. Vérifier les trois sorties totales
   du parking et utiliser **Utiliser les sorties du simulateur** si besoin.

Chaîne de mesure : LiXee L1/L2/L3 → simulateur (courant réel + bornes
virtuelles) → trois capteurs de courant total → gestionnaire. Les commandes
du gestionnaire ciblent les bornes virtuelles importées.

Les IDs des capteurs proviennent du registre HA (renommages acceptés) et les sous-entrées gardent un identifiant stable. Une deuxième synchronisation ne duplique pas les bornes. Les options ajustées manuellement dans le pilotage, notamment les délais et les seuils, **sont conservées** lors d'une resynchronisation : elles restent prioritaires sur les valeurs importées. Les bornes retirées du simulateur ne sont pas automatiquement supprimées.

## Journal et traçabilité

Le calcul et son exécution sont consultables dans **Journal de bord (Logbook)** de Home Assistant, par l'événement `ev_load_manager_audit` et dans les attributs du capteur **État de l'installation** (`recent_regulation_events` : les 20 derniers événements ; `pending_commands` : commandes en attente).

Les événements comprennent notamment :

- `overload` : valeurs totales, seuils et dépassements constatés par phase ;
- `calculation_start` : début de planification ;
- `calculation_step` : chaque pas virtuel de 1 A, la borne retenue, les phases et les valeurs avant/après ;
- `calculation_result` : consignes finales de la vague et dépassements résiduels prévisionnels ;
- `command` : ordre effectif envoyé à une borne ;
- `acknowledged` : confirmation du changement de consigne et, pour une baisse, de l'effet physique mesuré ;
- `ack_timeout` : absence de confirmation à l'expiration du délai, suivie d'un ordre d'arrêt ;
- `overload_cleared` : disparition du dépassement ;
- `error` : défaut interne ou échec de l'arrêt.

La durée de conservation des événements dans le Journal de bord dépend de la configuration du Recorder Home Assistant. Le capteur ne conserve que les 20 derniers événements en attributs ; les détails des calculs sont conservés dans le fichier de diagnostic et dans le log au niveau DEBUG. Les événements opérationnels restent au niveau INFO.

## Tests et limites

Lancer `python -m pip install pytest && python -m pytest -q tests`. Le dépôt contient des tests du planner, de l'import du simulateur **et du contrôleur avec un faux runtime HA** (planification itérative, commandes concurrentes, acquittements, arrêt, snapshots, redémarrage, erreurs). Les tests couvrent également le modèle du tableau de bord, les historiques, la validation des commandes manuelles et la priorité des réglages natifs. Un test Chromium vérifie le panneau avec 20 bornes, le journal, les graphiques, les commandes, les installations, les deux langues et la disposition mobile. Les tests sont définis dans `.github/workflows/tests.yml`.

Le test à 20 bornes vérifie le comportement sur 5 minutes simulées, avec rampes
physiques et variation de la charge hors bornes. Pour la régression croisée
sur les vrais modèles des deux dépôts (trois graines, 400 s par scénario,
20 bornes, limite 60 A) :

    CHARGING_SIMULATOR_PATH=../Charging-Station-Simulator python -m pytest -q -s tests/test_paired_simulator.py

Les tests exigent la stabilisation sous le seuil, aucun déclenchement virtuel,
aucune fausse non-confirmation et une reprise effective. Pour les deux intégrations
installées dans HA, le smoke-test du simulateur avec TEST_PAIRED_LONG=1
ajoute un essai à 20 bornes via les vrais services et capteurs.

Pour reproduire le test navigateur : `npm install --no-save playwright@1.56.1 && npx playwright install --with-deps chromium && node tests/test_dashboard_frontend.cjs`.

Le test d’intégration `tests/ha_smoke.py` démarre une instance locale isolée de Home Assistant Core 2025.12.5 avec des entités virtuelles. Il vérifie la création native d’une installation et d’une borne, les droits administrateur, le chargement du module JavaScript, l’historique WebSocket, les commandes manuelles, la réduction automatique en cas de surcharge et son acquittement dans le journal, puis le rechargement et le déchargement. Il vérifie aussi la modification des trois sources par WebSocket, le rejet des capteurs incompatibles et la conservation des seuils et des sous-entrées. Les tests couvrent les limites fixes communes, le choix de la source dynamique, ses unités, les valeurs indisponibles et la réactivation des valeurs fixes.

Pour le reproduire dans un environnement Python 3.13 séparé : `python -m pip install homeassistant==2025.12.5 home-assistant-frontend==20251203.3 && python tests/ha_smoke.py`.

**La version 0.5.1 a été testée sur cette instance locale isolée, pas sur une installation électrique réelle.** La version 0.5.2 ajoute la correction du cycle de vie du panneau et sa régression navigateur. Faire d'abord un essai sur le parking simulé et vérifier les journaux, les courants et les commandes. Aucun test logiciel ne remplace la validation des protections électriques.
