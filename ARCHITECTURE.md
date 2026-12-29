# Architecture — Pilotage recharge VE (`ev_load_manager`)

## Périmètre et responsabilités

Intégration HA de régulation, propriétaire des installations pilotées, des limites effectives, des snapshots de consigne nominale, de la sélection de stratégie et du journal de décisions. Elle ne modélise ni une batterie ni des rampes électriques fictives. Elle ne remplace pas une protection électrique réglementaire.

```mermaid
flowchart LR
  S[Capteurs réels ou sorties du simulateur] --> C[controller.py]
  C --> P[planner.py]
  P --> J[Stratégie Jinja facultative]
  J --> P
  P --> C
  C --> A[Entités HA de consigne / marche-arrêt]
  A --> S
  C --> R[Snapshots et audit]
  R --> D[Dashboard]
  D --> C
```

## Cinématique de décision et de confirmation

```mermaid
flowchart TD
    collecte["Collecte des mesures et des bornes"] --> projection["Calcul des courants effectifs : mesures + effets des commandes engagées"]
    projection --> depassement{"Au moins une phase au-dessus de sa limite ?"}
    depassement -- Oui --> strategie
    depassement -- Non --> attente_confirmation{"Commandes ou rampes encore en cours ?"}
    attente_confirmation -- Oui --> attente["Attente non bloquante"]
    attente_confirmation -- Non --> marge{"Au moins 1 A disponible et borne bridée ?"}
    marge -- Non --> fin["Fin du traitement"]
    marge -- Oui --> stabilisation{"Délai de stabilisation écoulé ?"}
    stabilisation -- Non --> attente
    stabilisation -- Oui --> changement{"Dernière tentative sans hausse possible et aucune variation notable ?"}
    changement -- Oui --> attente_changement["Attendre une variation ≥ 1 A ou un changement de configuration / état"]
    changement -- Non --> strategie
    attente --> collecte
    attente_changement --> collecte
    strategie["Stratégie Jinja sélectionnée (un seul jeu currents_a)"]
    strategie --> propositions["Propositions de consignes"]
    propositions --> repli["Calculateur de repli"]
    repli --> resultat["Plan définitif unique"]
    resultat --> action_possible{"Commande à envoyer ?"}
    action_possible -- Oui --> commandes["Commandes aux bornes"]
    commandes --> confirmation["Contrôle des confirmations"]
    confirmation --> collecte
    action_possible -- Non --> memoriser["Mémoriser l'échec de remontée, si applicable"]
    memoriser --> fin
```

Le contrôleur conserve mesures et prévisions **en interne**. Une seule série de
courants effectifs est fournie au Jinja (`currents_a`). Un dépassement
prévisionnel interrompt toute attente ; les commandes déjà engagées évitent
de réduire deux fois pour le même dépassement. Tant que les confirmations
physiques ne sont pas obtenues, aucune nouvelle augmentation n'est engagée.
Si aucune commande n'est en attente, une hausse sur une phase indépendante
stable peut être décidée avec une baisse sur une autre phase. La limite
entière est stricte ; aucun seuil de dépassement supplémentaire n'est ajouté.
La fenêtre cible est [limite - 1 A, limite], sous réserve de la capacité réelle
et de la granularité des bornes. Les événements réels imprévisibles peuvent
temporairement dépasser la limite : l'automate réagit mais n'est pas une
protection électrique. Après une tentative sans augmentation, une variation
cumulée d'au moins 1 A par rapport à cette tentative (ou changement d'état,
de consigne, de configuration ou de limite) autorise un nouveau calcul.

| Fichier | Responsabilité | Ne doit pas faire |
|---|---|---|
| `__init__.py` | Lifecycle d'une config entry, chargement/stockage snapshots et stratégie, plateformes | Décider une consigne |
| `config_flow.py`, `phase_config.py` | Configuration HA, validation des entrées et appartenance au parking, import/réconciliation | Commander les bornes |
| `limits.py` | Résolution d'une limite fixe ou capteur (A) | Simuler une coupure |
| `controller.py` | Coalescer événements, capturer/anticiper mesures, stabiliser, mémoriser, exécuter/attendre les commandes, journaliser | Implémenter une politique Jinja ou du code arbitraire |
| `planner.py` | Fonctions pures : excès, contrat JSON, filtrage, plan équilibré de baisse et complément de reprise simultanée | Accéder à HA, au réseau, à la persistance ou aux services |
| `reduction_policy.py` | Compilation et rendu Jinja sandboxé | Exécuter un service HA |
| `strategy_catalog.py` | Catalogue par installation, choix, exemples, cas virtuels reproductibles | Accéder aux bornes physiques ou aux snapshots vivants |
| `sensor.py` | Exposer l'état et les limites effectives HA | Dupliquer l'audit à chaque mesure |
| `dashboard.py`, `dashboard_model.py`, `frontend/panel.js` | WS administrateur, projection UI, historique en mémoire, paramétrage et diagnostics | Contourner les contrôles du moteur |

## Articulation avec le simulateur indépendant

Le gestionnaire fonctionne sans le simulateur. En production il lit les capteurs de courant total de l'installation, les trois courants par borne et l'état/consigne ; il commande les entités HA autorisées, via leur service standard.

Pour un parking virtuel :

1. **Charging Station Simulator** fabrique trois capteurs totaux = courant réel de base + somme des courants virtuels par phase. Le gestionnaire fait la distinction grâce à `simulator_entry_id` et aux identifiants du registre, pas au nom de l'entité.
2. L'import explicite `config_entries.flow.async_init('ev_load_manager', context={'source':'import'}, data=...)` crée/réconcilie la seule entrée de pilotage liée. Payload : `origin`, `simulator_entry_id`, `simulator_name`, `current_l1/l2/l3`, `max_l1/l2/l3`, liste `simulator_chargers` (clé stable `charging_station_simulator:<entry>:<index>`, nom, phases/entités de mesure, consigne, contrôle, valeurs marche/arrêt, min/max). Le manager valide le registre et protège les installations manuelles ; préserve les options existantes et les snapshots valides.
3. Les commandes restent les services HA `number.set_value`, `select.select_option` (et autres services configurés d'une vraie borne). Aucun appel direct au modèle physique du simulateur.
4. Pour éviter d'inonder Recorder, lecture optionnelle en mémoire des entités virtuelles appartenant **à ce parking** via `hass.data['charging_station_simulator_live_readers'][simulator_entry_id].read_live(entity_id)`, signal local `charging_station_simulator_<entry_id>_updated_live`. Contrat retour `{current_a, attributes?}`. En cas d'absence, fallback sur les états d'entités HA. Le registre est revérifié; aucune lecture croisée d'un autre parking.
5. Le simulateur lit les limites effectives via le capteur d'état de l'installation du manager (`<manager_entry>_installation_status` au registre). Le gestionnaire demeure seul propriétaire des limites pour un parking associé. Aucun retour de mesure du manager vers le capteur réel de base : ne jamais créer une boucle de mesure.

## Stratégies et tests

Contrat détaillé : [STRATEGIES.md](STRATEGIES.md). Le Jinja est une fonction de décision sur des données immuables ; pas une automatisation HA. Le planner filtre, complète et le contrôleur commande. Le catalogue est sauvegardé dans les options de la config entry HA, pas dans un fichier global. Les deux exemples sont immuables. Les simulations de test dans le manager ne sont que des instantanés synthétiques sans appels HA, distinctes du vrai simulateur de parking qui simule les rampes et l'énergie.

Tests : `tests/test_planner*.py`, `tests/test_strategy_api.py`, `tests/test_controller.py` (runtime fake), `tests/test_dashboard_frontend.cjs` (Chromium), `tests/ha_smoke.py`, `tests/test_paired_simulator.py` avec le dépôt Charging-Station-Simulator. Tester le moteur pur et le contrat inter-dépôts avant toute validation matérielle.

## Retrait du simulateur historique

`custom_components/ev_load_simulator` (0.1.0) était le prédécesseur du
simulateur indépendant et remplaçait l'ancien package YAML. Le code historique,
le package YAML et les anciens tests ne sont plus distribués à partir de
0.5.9. Les sept scénarios compatibles sont migrés dans
Charging-Station-Simulator (`tests/legacy_scenarios.json`, `test_migrated_scenarios.py`).
Le refus de commande et la non-confirmation sont couverts par les tests du
simulateur actuel et du contrôleur. Les comportements de rampe, bruit, limite
matérielle, fin de recharge, reprise, déclenchement et compteur sont couverts
par les tests modernes. Le code historique reste accessible dans Git (0.5.8).
Une ancienne installation HA du domaine `ev_load_simulator` doit être migrée
manuellement vers `charging_station_simulator` ; aucun appareil ou entité
n'est supprimé automatiquement sur l'instance HA.
