# Stratégies de pilotage — contrat v1 (0.5.10)

Ce document est à la fois la référence du contrat et le guide de création d'une
stratégie. Étudier aussi [ARCHITECTURE.md](ARCHITECTURE.md) pour la cinématique.

## 1. Créer et installer une stratégie

Dans **Pilotage VE → Paramétrage → Stratégies de pilotage**, créer, importer,
modifier et télécharger les fichiers Jinja avec le sélecteur de template natif
Home Assistant. Le sélecteur édite le texte ; l'exécution est isolée du
moteur de templates HA et ne donne aucun accès aux entités ni aux services.

Chaque fichier UTF-8 (16 Kio maximum) commence par un commentaire obligatoire :

```jinja
{# title: Politique personnelle
description: Décrire ici les règles de répartition, les priorités,
les hypothèses, les limites et le comportement en remontée.
#}
{{ {} | tojson }}
```

Ce modèle est exécutable : il laisse le calculateur de repli tout décider.
Le nom du fichier est l'identifiant ; le titre et la description complète
servent de documentation. Le catalogue accepte plusieurs stratégies, mais
une seule est sélectionnée. L'import n'active rien. Les deux exemples livrés
sont protégés, sélectionnables et téléchargeables ; importer une copie sous
un autre nom pour les personnaliser. Les stratégies, le choix actif et le délai
sont enregistrés dans les options de l'intégration incluses dans les
sauvegardes de configuration HA. Aucun fichier global supplémentaire.

## 2. Quand la stratégie est appelée

Le contrôleur collecte les courants mesurés et anticipe l'effet restant des
commandes déjà envoyées. Le Jinja ne voit que les courants effectifs, nommés
`currents_a`. Ils sont mesurés ou projetés selon l'état, jamais deux séries.
Le contrôleur calcule et vérifie indépendamment les effets.

- Dès qu'une phase dépasse sa limite **prévisionnelle** : calcul immédiat,
  même si une autre commande est en attente. Aucun délai ni marge de dépassement.
- Si une réduction déjà engagée suffit, attendre ses effets physiques ; inutile
  de réduire une seconde fois. Aucune augmentation pendant l'attente de
  confirmation ou une rampe connue. Un nouveau dépassement interrompt l'attente.
- Une fois les effets atteints, une phase stable avec au moins 1 A disponible
  et une borne bridée permet une tentative de remontée (délai réglable,
  15 secondes par défaut). Une hausse indépendante peut accompagner une baisse
  si aucune commande précédente n'est en attente.
- Si aucune hausse n'a été possible, ne rappeler la stratégie que si au moins
  un courant de phase ou de borne a varié d'au moins 1 A depuis cette tentative
  (les petits écarts se cumulent) ou si une limite, un nominal, une consigne,
  un état ou un raccordement a changé. Un dépassement n'est jamais filtré
  par cette règle.
- La confirmation d'une commande distingue l'acceptation HA et le courant
  effectivement atteint. La tolérance de mesure à la borne ne constitue
  **jamais** une tolérance de dépassement de l'installation. Une voiture
  qui demande moins que la consigne peut se stabiliser sous celle-ci.
- Objectif : limite − 1 A ≤ courant réel ≤ limite quand réalisable. La limite
  fournie est déjà la limite applicable : aucun coefficient 1,1 ajouté, aucune
  réserve fixe de 0,7 A. Une charge externe imprévisible ou une borne non
  pilotable peut provoquer un dépassement physique ; le gestionnaire ne
  remplace pas une protection électrique.

## 3. Contrat d'entrée

Un objet JSON immuable. `api_version` vaut **1** ; pas de mode global,
ni de métadonnée d'installation. Les phases peuvent simultanément demander
une baisse et disposer d'une marge indépendante.

### Pour chaque phase de l'installation

| Champ | Type | Signification |
|---|---|---|
| `currents_a` | Float (A) | Courant effectif total, mesuré ou projeté en tenant compte des effets encore attendus des commandes. |
| `limit_a` | Integer (A) | Limite stricte, fixe ou lue depuis l'entité configurée. Une valeur d'entité décimale est arrondie à l'inférieur. |
| `reduce_a` | Integer (A) | `ceil(max(0, currents_a - limit_a))`. Nombre d'ampères entiers à réduire ; 60,1 A pour 60 A donne 1. |
| `available_a` | Integer (A) | `floor(max(0, limit_a - currents_a))`. Capacité en pas entiers ; 59,9 A pour 60 A donne 0, 58,9 A donne 1. |

L'ancien `target_a` n'existe plus : la limite est l'unique cible. La réduction
arrondie indique l'effort en pas entiers, mais pour simuler précisément
l'effet physique d'un pas de consigne, utiliser les intensités décimales.
Ne pas confondre 1 A de changement de consigne et 1 A réellement libéré.

### Pour chaque borne

| Champ | Type | Signification |
|---|---|---|
| `id`, `name` | Texte | Identifiant stable de sortie, libellé. |
| `currents_a` | Objet | Exactement trois clés `l1`, `l2`, `l3` de type float (A) ou null (inconnu). Intensités effectives, non modifiables. |
| `phases` | Liste | Phases utilisées ou prévues au redémarrage. Non redondant : une borne arrêtée a 0 A sur les trois phases, mais peut être mono L2 ou triphasée. Vide si inconnu. |
| `setpoint_a` | Integer ou null | Autorisation actuelle (A), pas de 1 A. |
| `memorized_a` | Integer ou null | Autorisation nominale sauvegardée avant bridage, en lecture seule. |
| `min_a`, `max_a` | Integer | Limites matérielles de consigne (A). |
| `active` | Booléen | Borne en état de charge. |
| `editable` | Booléen | Une modification de consigne est possible dans ce cycle (baisse utile ou reprise admissible). Le moteur vérifie encore le sens, la marge et la cadence. |

Les flags de reprise et de redémarrage ne sont pas exposés : les valeurs
existantes suffisent. Pour une hausse, sélectionner une borne `editable`
avec un `memorized_a` non nul (non null en JSON) et :

- si `active` : `setpoint_a < min(memorized_a, max_a)` ;
- sinon : proposer `min_a` (même si la consigne est déjà égale au minimum).

Une borne inactive simplement terminée, débranchée ou arrêtée par l'utilisateur
n'est jamais rendue éditable pour un redémarrage. Le contrôleur vérifie
en interne que la borne a été arrêtée par l'automate et que toutes ses phases
peuvent accepter son minimum. Seul le calculateur interprète la proposition
comme une reprise ou un démarrage et le contrôleur émet les commandes.

Le contrôleur ne transmet pas les commandes en attente, les indicateurs internes de reprise, la demande du VE ou le
plafond interne de remontée. Les valeurs sont immuables pendant le rendu ;
le nominal est en lecture seule.

### Exemple complet

```json
{
  "api_version": 1,
  "phases": {
    "l1": {"currents_a": 65.2, "limit_a": 60, "reduce_a": 6, "available_a": 0},
    "l2": {"currents_a": 20.1, "limit_a": 60, "reduce_a": 0, "available_a": 39},
    "l3": {"currents_a": 59.7, "limit_a": 60, "reduce_a": 0, "available_a": 0}
  },
  "chargers": [
    {"id":"a","name":"Borne L1","currents_a":{"l1":20.1,"l2":0.0,"l3":0.0},"phases":["l1"],"setpoint_a":20,"memorized_a":null,"min_a":6,"max_a":32,"active":true,"editable":true},
    {"id":"b","name":"Borne L2","currents_a":{"l1":0.0,"l2":8.1,"l3":0.0},"phases":["l2"],"setpoint_a":8,"memorized_a":24,"min_a":6,"max_a":32,"active":true,"editable":true},
    {"id":"c","name":"Borne arrêtée L3","currents_a":{"l1":0.0,"l2":0.0,"l3":0.0},"phases":["l3"],"setpoint_a":6,"memorized_a":32,"min_a":6,"max_a":32,"active":false,"editable":false}
  ]
}
```

Une sortie possible : `{"a": 14, "b": 24}`. La baisse de a libère
6,1 A en L1 ; b ne peut augmenter que selon le plafond validé par le moteur.
L3 ne permet pas de redémarrer c.

## 4. Écrire du Jinja : exemples pratiques

### Retourner une baisse simple

```jinja
{# title: Réduction de la première borne
description: Réduire une borne pilotable qui peut soulager une phase
en surcharge. Le repli complète toutes les autres décisions.
#}
{% set ns = namespace(targets=[]) %}
{% for c in chargers if c.editable and c.active %}
  {% set candidate = c.setpoint_a - 1 %}
  {% if candidate >= c.min_a %}
    {% for p in c.phases %}
      {% if phases[p].reduce_a > 0 and c.currents_a[p] is not none and c.currents_a[p] > candidate %}
        {% set ns.targets = [[c.id, candidate]] %}
        {% break %}
      {% endif %}
    {% endfor %}
  {% endif %}
  {% if ns.targets %}{% break %}{% endif %}
{% endfor %}
{{ dict(ns.targets) | tojson }}
```

### Simuler une modification dans une copie de travail

Pour baisser un chargeur, appliquer le plafond à chaque phase. Le gain est
la différence des courants décimaux, pas nécessairement la différence de
consignes. Une voiture à 16 A sous une consigne de 32 A ne baisse pas
si l'on donne une nouvelle consigne de 24 A.

```jinja
{% set virtual = namespace(draws=[], totals=[]) %}
{% for p in phases %}
  {% set before = charger.currents_a[p] %}
  {% if before is not none %}
    {% set after = [before, target] | min %}
    {% set virtual.draws = virtual.draws + [[p, after]] %}
    {% set virtual.totals = virtual.totals + [[p, phases[p].currents_a - before + after]] %}
  {% endif %}
{% endfor %}
{% set new_draws = dict(virtual.draws) %}
{% set new_totals = dict(virtual.totals) %}
```

Dans cet extrait, `charger` et `target` sont des variables locales à définir
dans sa stratégie ; ce n'est pas un fichier complet à importer. Réutiliser
`new_draws` et `new_totals` dans les tours suivants. Ne jamais modifier les
entrées. Recalculer l'excès avec les valeurs décimales, ou utiliser
`ceil(max(0, total - limite))` pour l'exprimer en pas entiers.
Le contexte est reconstruit au prochain appel ; aucune persistance Jinja.

### Demander une remontée

```jinja
{# title: Reprise progressive
description: Demander un ampère de plus sur une borne éligible.
Le repli vérifie le nominal, la marge et la cadence.
#}
{% set ns = namespace(targets=[]) %}
{% for c in chargers if c.editable and c.memorized_a is not none and (not c.active or c.setpoint_a < [c.max_a, c.memorized_a] | min) %}
  {% set target = c.min_a if not c.active else [c.setpoint_a + 1, c.memorized_a, c.max_a] | min %}
  {% set gain = c.min_a if not c.active else target - c.setpoint_a %}
  {% set ok = namespace(value=true) %}
  {% for p in c.phases %}
    {% if phases[p].available_a < gain %}{% set ok.value = false %}{% endif %}
  {% endfor %}
  {% if ok.value %}
    {% set ns.targets = [[c.id, target]] %}
    {% break %}
  {% endif %}
{% endfor %}
{{ dict(ns.targets) | tojson }}
```

Ne jamais utiliser une baisse simplement proposée comme une marge pour
augmenter dans le même cycle ; attendre la confirmation. Une hausse
triphasée de 1 A nécessite 1 A disponible sur **chacune** des phases.
Le repli plafonne l'augmentation selon la capacité, le nominal et la cadence.

## 5. Sortie et contrôles du calculateur de repli

Sortie exclusivement un objet JSON `{id: consigne}` ; `{}` laisse le moteur
tout décider. Le plan final est unique : les propositions sont validées, les
baisses utiles intégrées, les excès restants résolus, puis les hausses
indépendantes autorisées. Le moteur commande lui-même la borne.

1. Objet JSON valide, sans texte parasite ni clé dupliquée, ≤64 Kio.
2. Identifiant connu et pilotable ; interdiction des bornes étrangères.
3. Nombre fini, arrondi à l'inférieur (`12.9 → 12`), chaînes, booléens,
   NaN et infinis rejetés. Minimum/maximum vérifiés après arrondi.
4. Baisse uniquement si elle réduit un excès effectif sur au moins une phase.
5. Hausse uniquement si la borne est éditable, possède un nominal mémorisé
   et satisfait les contrôles internes de reprise. Ne pas dépasser le nominal
   ni le maximum ; plafonnement par le moteur. Pour une borne inactive,
   seul un redémarrage autorisé par le moteur peut être réalisé, au minimum.
6. Budget cumulatif pour toutes les phases concernées : deux mono demandant
   +4 A sur la même phase avec 6 A disponibles ne peuvent l'obtenir toutes deux.
7. Aucune hausse pendant une attente physique, sur une phase affectée par
   délestage, ni avec une marge inférieure à 1 A. Une hausse par phase et
   cycle, grande marge jusqu'à 80 % de la limite puis pas de 4 A maximum.
8. Propositions incohérentes rejetées individuellement et journalisées ;
   erreur globale, timeout ou absence de Jinja : stratégie Python seule.
9. Repli : équilibrer les courants par pas de 1 A, à égalité privilégier la
   couverture des phases surchargées puis le mono. Si les minima ne
   suffisent pas, arrêter des bornes nécessaires. Une charge externe seule
   au-dessus de la limite est insoluble et doit être journalisée.
10. Vérifier les confirmations et recalculer à partir des mesures suivantes.
    Aucune nouvelle commande incompatible sur une borne non confirmée.
    En cas de nouveau dépassement, un ordre déjà accepté peut être durci.

### Exemples complets protégés et téléchargeables

- [Optimisation maximale](custom_components/ev_load_manager/examples/optimisation_maximale.jinja) :
  équilibrage des intensités par borne, priorité aux phases en surcharge,
  mono à égalité ; reprise des faibles consignes et redémarrage.
- [Gros consommateurs](custom_components/ev_load_manager/examples/gros_consommateurs.jinja) :
  classer par somme des trois intensités effectives, réduire de 1 A le plus
  gros consommateur pouvant soulager une phase surchargée, reclasser.
  Une tri à 16 A (48 A cumulés) précède une mono à 32 A. En reprise,
  privilégier les gros consommateurs et les redémarrages.

## 6. Sécurité, fonctions autorisées et tests

Les imports et modifications sont analysés et compilés immédiatement.
Les références HA (`states`, `state_attr`, `hass`, services), imports/include,
accès privés et appels arbitraires sont interdits, même dans une branche morte.
Helpers purs : `namespace`, `dict`, `range`, `budget_ok()`, macros et méthodes
de lecture de dictionnaires. Filtres : tojson, int, float, round, min, max,
sum, length, sort, list, map, selectattr, rejectattr, default, abs, first, last.
Pour les pas entiers utiliser `round(0,"ceil") | int` ou
`round(0,"floor") | int`. Les deux exemples rendent un plan partiel au besoin
avec le budget coopératif de 150 ms ; le moteur termine le calcul. Le timeout
250 ms arrête l'attente du contrôleur mais ne tue pas une tâche Python déjà en
exécution ; utiliser des boucles bornées, sans récursion ni code extérieur.

Dans Paramétrage, sélectionner une stratégie et cliquer **Tester (12 cas)**.
Quatre cas de baisse, quatre de hausse, quatre mixtes, générés selon la
topologie, minima, maxima et limite réelle de l'installation.
Le seed et un rapport JSON permettent de reproduire les entrées, propositions,
rejets, plan final, excès résiduels et taux d'utilisation. Les cas non
réalisables sont distingués ; aucune commande physique n'est envoyée.
Tester puis activer. Télécharger une copie avant d'éditer une stratégie.
