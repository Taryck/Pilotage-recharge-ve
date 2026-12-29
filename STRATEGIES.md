# Stratégies de pilotage — contrat v2 (0.5.9)

## Configuration et sauvegarde

Dans **Pilotage VE → Paramétrage → Stratégies de pilotage**, télécharger, créer,
importer ou modifier un fichier Jinja à l'aide du sélecteur de template natif
Home Assistant. Le sélecteur sert à éditer du texte ; le rendu du Jinja de
régulation se fait dans un environnement isolé distinct du moteur HA.

Les deux exemples intégrés sont sélectionnables, téléchargeables et non
supprimables/non modifiables. Pour les personnaliser, importer une copie sous un
autre nom. Un nombre non limité fonctionnellement de stratégies personnelles
peut coexister ; une seule est active. Un import ne sélectionne rien. Les
sources, titres, descriptions, choix actif et délai sont conservés dans les
options de la config entry Home Assistant (configuration HA incluse dans les
sauvegardes qui couvrent la configuration). Les exemples sont livrés avec le
composant. Aucun fichier global supplémentaire à gérer. L'ancien contrat v1
et le fichier global de la 0.5.8 ne sont plus lus.

Chaque fichier commence obligatoirement par un commentaire de documentation :

```jinja
{# title: Politique personnelle
description: Décrire ici les règles de répartition, les priorités,
les hypothèses, les limites et le comportement en remontée.
#}
{{ {} | tojson }}
```

Le nom du fichier est l'identifiant de la stratégie, le titre est affiché dans
la liste et la description complète dans le panneau. Le titre n'a pas d'effet
sur le calcul. Tous les fichiers sont UTF-8 ; limite 16 Kio par source.

## Exemples intégrés

- [Optimisation maximale](custom_components/ev_load_manager/examples/optimisation_maximale.jinja) :
  en baisse, rapprocher les intensités autorisées ; réduire le plus grand
  courant prévisionnel par pas de 1 A, en privilégiant la couverture des phases
  en surcharge, puis le monophasé à égalité. En remontée, redémarrages puis
  faibles consignes. Objectif : équilibrage et taux d'utilisation élevé, pas
  une garantie d'optimalité globale.
- [Gros consommateurs](custom_components/ev_load_manager/examples/gros_consommateurs.jinja) :
  classer par **somme des trois courants prévisionnels**, non par maximum d'une
  phase ; réduire de 1 A la borne au plus grand total parmi celles capables de
  soulager une phase surchargée. Recalculer les trois intensités et reclassement
  à chaque pas. Une triphasée à 16 A représente 48 A cumulés ; elle est réduite
  avant une monophasée à 32 A si elles peuvent toutes deux soulager la surcharge.
  En remontée, prioriser redémarrages et gros consommateurs.

Les deux calculent la baisse et la hausse dans le même rendu et retournent un
seul objet JSON. Elles utilisent une limite coopérative de calcul de 150 ms
(`budget_ok()`) pour rendre un plan partiel avant le timeout de 250 ms ; le
moteur Python complète.

## Cinématique

```mermaid
flowchart TD
    changement_mesure["Changement de courant L1, L2, L3 ou de limite"] --> detection_depassement{"Dépassement mesuré ou prévu ?"}
    detection_depassement -- Oui --> collecte_donnees["Collecte des bornes, mesures et prévisions"]
    detection_depassement -- Non --> marge_disponible{"Marge disponible sous la limite et borne bridée ?"}
    marge_disponible -- Non --> fin_evenement["Fin du traitement"]
    marge_disponible -- Oui --> stabilisation{"Délai de stabilité écoulé sur les phases utiles ?"}
    stabilisation -- Non --> attente_interruptible["Attente non bloquante"]
    attente_interruptible --> detection_depassement
    stabilisation -- Oui --> collecte_donnees
    collecte_donnees --> strategie_selectionnee{"Stratégie sélectionnée ?"}
    strategie_selectionnee -- Oui --> execution_jinja["Exécuter le Jinja sur les trois phases"]
    execution_jinja --> validation_propositions["Filtrer et arrondir les propositions"]
    strategie_selectionnee -- Non --> repli["Calculateur de repli"]
    validation_propositions --> repli
    repli --> plan_final["Plan final unique"]
    plan_final --> envoi_commandes["Envoyer les commandes"]
    envoi_commandes --> confirmations["Contrôler confirmations et effets physiques"]
    confirmations --> depassement_persistant{"Dépassement persistant ?"}
    depassement_persistant -- Oui --> collecte_donnees
    depassement_persistant -- Non --> fin_correction["Fin de la correction"]
```

La temporisation de stabilisation (15 s par défaut, réglable de 0 à 300 s)
n'est jamais un sleep bloquant. Tout événement de surcharge interrompt l'attente
et déclenche le calcul urgent. La temporisation est suivie par phase ; une
phase en surcharge n'empêche pas une hausse indépendante sur une autre phase
stable. Les commandes de montée gardent leur cadence de 10 s et leur réserve
de 0,7 A ; on ne dépense pas le courant d'une réduction non confirmée.
Les mesures et commandes évoluant entre collecte et rendu, une proposition
obsolète est abandonnée ; en urgence le moteur recalcule sans Jinja sur des
mesures fraîches pour ne pas affamer le délestage.

## Contrat d'entrée

Un seul instantané JSON ; **pas de mode global** et aucune métadonnée
d'installation. Une phase peut demander une réduction, une autre disposer de
courant. Les données d'entrée sont immuables.

| Clé | Signification |
|---|---|
| `api_version` | 2 |
| `phases` | Dictionnaire à trois clés obligatoires : `l1`, `l2`, `l3` |
| `chargers` | Liste de toutes les bornes, actives ou non |

Pour chaque phase :

| Champ | Unité / type | Signification |
|---|---|---|
| measured_a | A, réel | Courant total réellement mesuré |
| projected_a | A, réel | Courant total prévu, incluant la réaction attendue aux commandes déjà engagées |
| limit_a | A, réel | Limite dure |
| target_a | A, réel | Cible de réduction, avec réserve si applicable |
| reduce_a | A, réel | Excès prévu à supprimer |
| available_a | A, réel | Marge d'augmentation théorique après réserve, sans déduire une baisse proposée mais pas confirmée |

Pour chaque borne :

| Champ | Type | Signification |
|---|---|---|
| id | texte | Identifiant stable utilisé dans la sortie |
| name | texte | Libellé |
| currents_a | objet | Exactement trois valeurs : l1, l2, l3 ; ampères mesurés (décimaux), null si inconnus |
| projected_a | objet | Exactement trois valeurs : l1, l2, l3 ; consommation prévisionnelle de la borne |
| phases | liste | Phases effectivement utilisées ou prévues pour un redémarrage |
| setpoint_a | entier ou null | Consigne courante en A (les anciennes fractions sont représentées au cran inférieur) |
| memorized_a | entier ou null | Nominal mémorisé par l'automate, **lecture seule** |
| min_a, max_a | entiers | Min/max matériels en A |
| active | booléen | En charge |
| editable | booléen | Borne pilotable pendant le cycle |
| can_restore | booléen | Une remontée est autorisée durant ce cycle |
| restart | booléen | Borne arrêtée par l'automate et éligible à un redémarrage |

Les données de commande en attente, le plafond interne de remontée et la
demande estimée du VE ne font plus partie de l'API. Le contrôleur les emploie
en interne pour construire la prévision et sécuriser les décisions. Il ne faut
pas confondre consigne et consommation : une voiture de 16 A consomme 16 A
même si sa borne autorise 32 A.

### Exemple complet : surcharge L1 et capacité libre L2/L3

```json
{
  "api_version": 2,
  "phases": {
    "l1": {"measured_a": 65.2, "projected_a": 65, "limit_a": 60, "target_a": 59.3, "reduce_a": 5.7, "available_a": 0},
    "l2": {"measured_a": 20.1, "projected_a": 20, "limit_a": 60, "target_a": 60, "reduce_a": 0, "available_a": 39.3},
    "l3": {"measured_a": 12, "projected_a": 12, "limit_a": 60, "target_a": 60, "reduce_a": 0, "available_a": 47.3}
  },
  "chargers": [
    {"id":"a","name":"Borne L1","currents_a":{"l1":20.1,"l2":0,"l3":0},"projected_a":{"l1":20,"l2":0,"l3":0},"phases":["l1"],"setpoint_a":20,"memorized_a":null,"min_a":6,"max_a":32,"active":true,"editable":true,"can_restore":false,"restart":false},
    {"id":"b","name":"Borne L2","currents_a":{"l1":0,"l2":8.1,"l3":0},"projected_a":{"l1":0,"l2":8,"l3":0},"phases":["l2"],"setpoint_a":8,"memorized_a":24,"min_a":6,"max_a":32,"active":true,"editable":true,"can_restore":true,"restart":false}
  ]
}
```

Sortie possible : `{"a": 14, "b": 24}`. Le repli conserve 14 A sur la borne a
si cela résout l'excès et limite la remontée de b à la valeur sûre pour ce cycle.
Ces deux commandes sont distinctes et portent sur des phases indépendantes.

### Comment mettre à jour projected_a pendant un calcul ?

Les entrées restent en lecture seule. Créer une copie virtuelle avec
`namespace`, sans modifier le contexte. Pour une baisse à `target` :

```jinja
{% set virtual = namespace(draws=[], gain=[]) %}
{% for p in phases %}
  {% set before = charger.projected_a[p] %}
  {% if before is not none %}
    {% set after = [before, target] | min %}
    {% set virtual.draws = virtual.draws + [[p, after]] %}
    {% set virtual.gain = virtual.gain + [[p, before - after]] %}
  {% endif %}
{% endfor %}
{% set new_draws = dict(virtual.draws) %}
{% set gains = dict(virtual.gain) %}
```

Soustraire les gains de l'excès virtuel pour chaque phase, remplacer les
prévisions de la borne dans la copie, puis reclasser. Pour une hausse,
le delta de consigne est majorant conservateur de courant supplémentaire sur
chaque phase utilisée ; ne jamais dépenser une baisse virtuelle comme marge
de remontée du même cycle. Au cycle suivant le contrôleur fournit à nouveau
les valeurs réelles/prévues ; aucune persistance de l'état Jinja.

## Sortie et contrôles

Objet JSON `{id: consigne}` exclusivement ; `{}` laisse le moteur gérer.
Aucune action de service, aucun arrêt direct, aucune écriture du nominal.
Les valeurs égales à la consigne sont des no-op.

1. JSON objet valide, clés uniques, aucun texte parasite, résultat ≤64 Kio.
2. Chaque clé désigne une borne connue et pilotable. Une clé inconnue ou
   appartenant à un autre parking est refusée.
3. Nombre fini ; arrondir au cran inférieur (`12.9 → 12`), rejeter chaînes,
   booléens, NaN et infinis. Min/max contrôlés **après** arrondi.
4. Une baisse doit soulager au moins une phase en surcharge : passer de 32 à
   24 A ne libère rien si le VE consomme déjà 16 A.
5. Une hausse ne dépasse jamais le nominal mémorisé ni le maximum matériel.
   Le repli plafonne la demande de hausse à la capacité réelle de ce cycle.
6. Exemple : une tri à +3 A implique jusqu'à +3 A sur **chacune** des trois
   phases. Si L3 n'a que 2 A de libre, la hausse de 3 A est interdite.
7. Le budget est partagé : deux mono L2 demandant +4 A chacune pour une marge
   de 6 A ne peuvent pas toutes deux être satisfaites. Le repli traite les
   propositions dans l'ordre et applique la cadence (au plus une hausse par phase).
8. Une hausse ne réutilise jamais une baisse non confirmée ni une phase
   en surcharge ou concernée par le délestage du plan courant. Ne pas
   concurrencer une commande en attente sur une même borne.
9. Rejeter individuellement les propositions incohérentes et journaliser ;
   erreur globale, timeout ou absence de Jinja : plan de repli seul. Seul le
   calculateur retourne le plan final. Il applique les baisses valides,
   complète l'excès restant, arrête au besoin une borne au minimum ou active
   non mesurable, puis traite les hausses indépendantes avec les limites de
   rythme, disponibilité et marge. L'utilisateur ne reçoit jamais deux
   commandes successives pour une même décision.
10. L'automate contrôle la confirmation et les mesures après envoi. Un
    dépassement exclusivement dû à des consommateurs hors bornes est
    insoluble par le gestionnaire et doit être journalisé.

## Sécurité à l'import et à l'exécution

Les sources importées/éditées sont analysées et compilées immédiatement. Les
références HA (`states`, `state_attr`, `hass`, services), imports/include,
accès privés et appels arbitraires sont interdits, même dans une branche morte.
Seuls les helpers purs (`namespace`, `dict`, `range`, `budget_ok`, macros et
méthodes de lecture de dictionnaires) et une liste de filtres de calcul/tri/JSON
sont autorisés. Le bac à sable immutable ne reçoit aucun objet HA. Les
variables sont strictes et les données de sortie toujours contrôlées.
Les limites de taille, de boucles et de temps réduisent le risque de calcul
excessif. Le délai de 250 ms arrête l'attente du contrôleur mais ne tue pas une
tâche Python déjà en exécution ; utiliser des boucles bornées, sans récursion
ni code extérieur non vérifié. Réservé à un administrateur HA de confiance.

## Banc de test

Tester 12 cas reproductibles, quatre de baisse, quatre de hausse et quatre
mixtes, à partir de la topologie, minima, maxima et limite de l'installation.
Une installation tout triphasée peut ne pas permettre de hausse indépendante
pendant une baisse. Le rapport JSON distingue les scénarios non réalisables,
propositions, rejets, plan consolidé, excès résiduels et taux d'utilisation.
Aucune commande réelle, même en dehors d'un parking simulé.
