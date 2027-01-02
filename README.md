# Hydro-Pannes

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![GitHub Release](https://img.shields.io/github/release/johnjohn-11/hydropannes.svg)](https://github.com/johnjohn-11/hydropannes/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![HA Version](https://img.shields.io/badge/Home%20Assistant-2026.9%2B-blue.svg)](https://www.home-assistant.io/)

🇬🇧 [English version](README.en.md)

Intégration Home Assistant qui suit l'état du service d'Hydro-Québec pour un ou plusieurs lieux de consommation : pannes en cours, interruptions planifiées et estimation du rétablissement. Elle affiche la même chose que le site [Info-pannes](https://pannes.hydroquebec.com/pannes/).

> ⚠️ **Cette intégration n'est pas affiliée à Hydro-Québec.** En cas de problème, ouvrez une [issue sur GitHub](https://github.com/johnjohn-11/hydropannes/issues). Ne contactez pas le service à la clientèle d'Hydro-Québec.

## Fonctionnalités

- 🔌 Pannes en cours, panne majeure et rétablissement graduel, comme sur Info-pannes
- 🔧 Étape de l'intervention, cause, adresses touchées et heure de rétablissement estimée
- 📅 Interruptions planifiées, aussi dans un calendrier Home Assistant
- 📍 Plusieurs lieux, chacun avec son propre appareil
- ⚡ Relevé toutes les 60 secondes pendant une panne, toutes les 3 minutes sinon
- 🔔 Événement `hydropannes_data_changed` à chaque changement des données

## Installation

### Marketplace (recommandé)

[![Ouvrir dans le Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=johnjohn-11&repository=hydropannes&category=integration)

Ou dans le Marketplace, intégré à Home Assistant depuis 2026.11 : l'onglet **Ajouter grâce à un lien**, entrer `https://github.com/johnjohn-11/hydropannes` comme **Lien GitHub** avec le type **Intégration**, installer « Hydro-Pannes », puis redémarrer Home Assistant. L'ajout d'un dépôt demande de connecter un compte GitHub.

Avec Home Assistant 2026.9 ou 2026.10 et HACS : les 3 points en haut à droite → **Dépôts personnalisés**, ajouter la même adresse avec la catégorie **Intégration**.

### Installation manuelle

Télécharger `hydropannes.zip` de la dernière [release](https://github.com/johnjohn-11/hydropannes/releases/latest), extraire son contenu dans `config/custom_components/hydropannes/`, puis redémarrer Home Assistant.

## Configuration

[![Ajouter l'intégration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=hydropannes)

Ou **Paramètres** → **Appareils et services** → **+ Ajouter une intégration** → « Hydro-Pannes ». Deux façons de trouver le lieu :

- **Rechercher par adresse** : code postal, numéro civique et, s'il y a lieu, appartement. Si plusieurs lieux correspondent, choisir le bon dans la liste. L'adresse sert seulement à trouver le numéro et n'est pas conservée.
- **Entrer le numéro** : le numéro de lieu de consommation à 10 chiffres (voir le [guide domo-quebec](https://github.com/domo-quebec/domo-quebec/blob/main/hydro-quebec/configuration_info-panne.md) pour le trouver).

Donner ensuite un **nom** au lieu (« Maison », « Chalet »). Répéter pour chaque lieu.

- **Renommer un lieu** : les 3 points à côté du lieu → **Renommer**. Les `entity_id` existants ne changent pas.
- **Corriger le numéro** : les 3 points → **Reconfigurer**. Les entités et l'historique sont conservés.

## Entités

Dans les exemples, `maison` est le nom donné au lieu.

| Entité | Description |
|--------|-------------|
| `sensor.maison_info_pannes` | État général du service (voir les états ci-dessous) |
| `sensor.maison_statut_intervention` | Étape de l'intervention, avec un attribut `description` |
| `sensor.maison_retablissement` | Étape du rétablissement : en évaluation, prévu ou en révision |
| `sensor.maison_cause` | Cause de la panne, avec les attributs `description` et `code_cause` |
| `sensor.maison_niveau_urgence` | Normal ou panne majeure |
| `sensor.maison_adresses_touchees` | Nombre d'adresses touchées (attribut `arrondi` : le libellé du site, par exemple « 150 ou moins ») |
| `sensor.maison_date_debut` | Début de la panne ou de l'interruption |
| `sensor.maison_date_fin` | Fin réelle ou estimée (attribut `fin_estimee_min` quand Hydro-Québec donne une fourchette) |
| `sensor.maison_delai_avant_retablissement` | Temps restant avant le rétablissement estimé |
| `sensor.maison_duree` | Durée de la panne en secondes |
| `sensor.maison_derniere_maj` | Dernière mise à jour des données *(désactivé par défaut)* |
| `sensor.maison_lieu_consommation` | Numéro de lieu de consommation, pour distinguer les lieux dans les journaux *(diagnostic, désactivé par défaut)* |
| `binary_sensor.maison_etat_du_service` | `on` pendant une panne ou une interruption planifiée en cours |
| `binary_sensor.maison_intervention_planifiee` | `on` quand une interruption planifiée est à venir ou en cours. Ses attributs donnent `debut`, `fin`, `duree_prevue`, le créneau `report_debut` / `report_fin` affiché « En cas de report » et `interruptions_suivantes`. Pour une interruption de 8 h ou plus, quand Hydro-Québec annonce un rétablissement graduel, `reprise_graduelle_possible` vaut `true` et `fin_au_plus_tard` donne la fin jusqu'à 5 h plus tard, comme sur le site |
| `calendar.maison_interruptions_planifiees` | Les interruptions planifiées non annulées, visibles dans le panneau Calendrier |

Les textes des attributs `description` et `arrondi` suivent la langue de Home Assistant (français ou anglais).

### États

Dans une automatisation, utilisez l'état (`states()`). Le libellé traduit s'obtient avec `state_translated()`.

**`info_pannes`** : `aucune_panne`, `panne_en_cours`, `panne_majeure`, `reprise_graduelle`, `service_retabli`, `interruption_planifiee_en_cours`, `interruption_planifiee_a_venir`, `interruption_planifiee_terminee`, `interruption_planifiee_annulee`, `interruption_planifiee_reportee`. Pour une interruption annulée ou reportée, l'attribut `raison_annulation` donne la raison. L'attribut `dernier_changement` donne l'heure du dernier changement d'état vu depuis le démarrage.

**`statut_intervention`** : `evaluation_travaux`, `equipe_designee`, `travaux_en_cours`, `travaux_par_priorite`, `retablissement_en_evaluation`, `retablissement_prevu`, `fin_non_determinee`, `reprise_graduelle`, `service_retabli`, `interruption_planifiee_a_venir`, `interruption_planifiee_reportee`, `interruption_planifiee_annulee`.

**`retablissement`** : `en_evaluation`, `prevu`, `en_revision`.

**`niveau_urgence`** : `normal`, `panne_majeure`.

**`cause`** : une des 23 causes d'Info-pannes, par exemple `foudre`, `vents_violents`, `dommages_vegetation` ou `indeterminee`. La liste complète est dans l'attribut `options` de l'entité.

## Exemples d'automatisation

<details>
<summary><b>Notification lors d'une panne</b></summary>

```yaml
triggers:
  - trigger: state
    entity_id: sensor.maison_info_pannes
    to:
      - panne_en_cours
      - panne_majeure
      - reprise_graduelle
    not_from:
      - panne_en_cours
      - panne_majeure
      - reprise_graduelle
      - unknown
      - unavailable
actions:
  - action: notify.mobile_app_votre_telephone
    data:
      title: "⚡ Panne électrique"
      message: >
        {% set fin = as_timestamp(states('sensor.maison_date_fin'), 0) %}
        Cause : {{ state_translated('sensor.maison_cause') if states('sensor.maison_cause') != 'unknown' else 'inconnue' }}.
        Rétablissement estimé : {{ fin | timestamp_custom('%H:%M') if fin else 'en évaluation' }}.
```

</details>

<details>
<summary><b>Rappel la veille d'une interruption planifiée</b></summary>

```yaml
triggers:
  - trigger: time
    at: "20:00:00"
actions:
  - action: calendar.get_events
    target:
      entity_id: calendar.maison_interruptions_planifiees
    data:
      start_date_time: "{{ today_at() + timedelta(days=1) }}"
      end_date_time: "{{ today_at() + timedelta(days=2) }}"
    response_variable: agenda
  - repeat:
      # Sans une interruption commencée avant demain et pas encore finie.
      for_each: "{{ agenda['calendar.maison_interruptions_planifiees'].events | selectattr('start', 'ge', (now() + timedelta(days=1)).strftime('%Y-%m-%d')) | list }}"
      sequence:
        - action: notify.mobile_app_votre_telephone
          data:
            title: "📅 Interruption planifiée demain"
            message: >
              De {{ as_timestamp(repeat.item.start) | timestamp_custom('%H:%M') }}
              à {{ as_timestamp(repeat.item.end) | timestamp_custom('%H:%M') }}.
```

</details>

<details>
<summary><b>Service rétabli</b></summary>

```yaml
triggers:
  - trigger: state
    entity_id: sensor.maison_info_pannes
    to: service_retabli
    not_from:
      - unknown
      - unavailable
actions:
  - action: notify.mobile_app_votre_telephone
    data:
      title: "✅ Service rétabli"
      message: >
        {% set s = (states('sensor.maison_duree') | float(0) * {'min': 60, 'h': 3600, 'd': 86400}.get(state_attr('sensor.maison_duree', 'unit_of_measurement'), 1)) | round | int %}
        {% set m = (s / 60) | round | int %}
        ⏱️ Durée : {{ 'inconnue' if not s else s ~ ' s' if s < 60 else m ~ ' min' if m < 60 else m // 60 ~ ' h ' ~ m % 60 ~ ' min' }}
        ⚠️ Cause : {{ state_translated('sensor.maison_cause') if states('sensor.maison_cause') != 'unknown' else 'inconnue' }}
```

</details>

<details>
<summary><b>Interruption planifiée annulée ou reportée</b></summary>

```yaml
triggers:
  - trigger: state
    entity_id: sensor.maison_info_pannes
    to:
      - interruption_planifiee_annulee
      - interruption_planifiee_reportee
    not_from:
      - unknown
      - unavailable
actions:
  - action: notify.mobile_app_votre_telephone
    data:
      title: "{{ '🚫' if trigger.to_state.state == 'interruption_planifiee_annulee' else '📅' }} {{ state_translated('sensor.maison_info_pannes') }}"
      message: >
        {% set raisons = {
          'planification_modifiee': 'Modification de la planification des travaux',
          'travaux_deja_realises': 'Travaux déjà réalisés',
          'demande_tiers': "Changement à la demande d'un tiers",
          'conditions_meteorologiques': 'Conditions météorologiques',
          'autres_travaux_urgents': 'Autres travaux urgents'} %}
        {% set raison = state_attr('sensor.maison_info_pannes', 'raison_annulation') %}
        📝 Raison : {{ raisons.get(raison, raison) if raison else 'non précisée' }}
```

</details>

<details>
<summary><b>Heure de fin modifiée pendant une panne</b></summary>

```yaml
triggers:
  - trigger: state
    entity_id: sensor.maison_date_fin
    not_from:
      - unavailable
    not_to:
      - unknown
      - unavailable
    # Laisse le capteur Info-pannes se mettre à jour avant la condition
    for:
      seconds: 1
conditions:
  - condition: state
    entity_id: sensor.maison_info_pannes
    state:
      - panne_en_cours
      - panne_majeure
      - reprise_graduelle
actions:
  - action: notify.mobile_app_votre_telephone
    data:
      title: "🕐 Nouvelle heure de rétablissement"
      message: >
        {{ as_timestamp(trigger.from_state.state) | timestamp_custom('%H:%M') if trigger.from_state.state != 'unknown' else "En évaluation" }}
        → {{ as_timestamp(trigger.to_state.state) | timestamp_custom('%H:%M') }}
```

</details>

## Blueprint de notification

[![Importer le blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fjohnjohn-11%2Fhydropannes%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fhydropannes%2Fnotifications.yaml)

Envoie une notification à chaque changement de l'état Info-pannes d'un lieu (panne, panne majeure, rétablissement, interruption planifiée annoncée, commencée, terminée, annulée ou reportée), avec le début, la fin, la cause, l'étape des travaux et les adresses touchées. En option, il avertit aussi d'une nouvelle étape, d'une nouvelle heure de fin ou d'un changement du nombre d'adresses touchées pendant une panne. Un changement survenu pendant que les données étaient indisponibles est notifié à leur retour. Les textes sont en français.

## Carte de suivi

L'intégration fournit une carte de tableau de bord qui reprend le suivi du site Info-pannes : l'état du lieu, les étapes de l'intervention pendant une panne ou une interruption planifiée, le début, la fin prévue, la cause, les adresses touchées et la prochaine interruption planifiée.

```yaml
type: custom:hydropannes-card
entity: sensor.maison_info_pannes
```

`entity` est le capteur Info-pannes du lieu. Les autres entités sont trouvées sur le même appareil. `title` remplace le nom de l'appareil affiché en haut de la carte.

## Exemple de carte

Une carte Markdown qui s'affiche seulement pendant une panne ou une interruption planifiée :

<details>
<summary><b>YAML</b></summary>

```yaml
type: markdown
visibility:
  - condition: state
    entity: sensor.maison_info_pannes
    state_not: aucune_panne
  - condition: state
    entity: sensor.maison_info_pannes
    state_not: unavailable
content: >
  {% set etat = states('sensor.maison_info_pannes') %}
  {% set emojis = {'panne_en_cours': '❌', 'panne_majeure': '🚨',
    'reprise_graduelle': '🔁', 'service_retabli': '✅',
    'interruption_planifiee_a_venir': '📅', 'interruption_planifiee_en_cours': '🔧',
    'interruption_planifiee_terminee': '✅', 'interruption_planifiee_annulee': '🚫',
    'interruption_planifiee_reportee': '📅'} %}
  {% set debut = as_timestamp(states('sensor.maison_date_debut'), 0) %}
  {% set fin = as_timestamp(states('sensor.maison_date_fin'), 0) %}

  ## {{ emojis.get(etat, '⚡') }} {{ state_translated('sensor.maison_info_pannes') }}

  🕐 **Début** : {{ debut | timestamp_custom('%d/%m %H:%M') if debut else 'Inconnu' }}

  ⏳ **Fin estimée** : {{ fin | timestamp_custom('%d/%m %H:%M') if fin else 'Inconnue' }}

  {% if has_value('sensor.maison_cause') %}⚠️ **Cause** : {{ state_translated('sensor.maison_cause') }}{% endif %}

  {% if has_value('sensor.maison_statut_intervention') %}🚧 **Statut** : {{ state_translated('sensor.maison_statut_intervention') }}{% endif %}

  {% if has_value('sensor.maison_adresses_touchees') %}🏠 **Adresses touchées** : {{ states('sensor.maison_adresses_touchees') }}{% endif %}
```

</details>

## Événement `hydropannes_data_changed`

Émis à chaque changement des données d'un lieu, avec `entry_id`, `lieu_consommation`, `timestamp` et le payload complet dans `data`. Utile pour journaliser les changements. Le premier relevé après un démarrage n'émet rien.

## Limites connues

- L'intégration lit l'API publique du site Info-pannes, qui n'est pas documentée. Hydro-Québec peut la changer sans préavis. Une carte apparaît alors dans **Réparations**.
- Le calendrier montre seulement les interruptions que l'API liste encore. Hydro-Québec retire une interruption quelque temps après sa fin et elle disparaît alors du calendrier.
- Le rétablissement graduel annoncé par le site pendant une panne en cours n'est pas encore repris.
- Les textes des attributs et du calendrier sont en français, ou en anglais quand Home Assistant est configuré dans une autre langue.

## Désinstallation

1. **Paramètres** → **Appareils et services** → « Hydro-Pannes ».
2. Pour chaque lieu : les 3 points → **Supprimer**.
3. Avec le Marketplace ou HACS : y désinstaller « Hydro-Pannes ». Sinon : supprimer le dossier `config/custom_components/hydropannes`.
4. Redémarrer Home Assistant.

## Dépannage

- **Le numéro est refusé** : il doit comporter exactement 10 chiffres.
- **Les entités sont indisponibles** : l'API d'Hydro-Québec ne répond pas ou a répondu dans un format inattendu. Le message d'erreur est dans les journaux et une carte apparaît dans **Réparations** si la structure de l'API a changé.
- **Journalisation de débogage** : sur la page de l'intégration, les 3 points → **Activer la journalisation de débogage**. Reproduire le problème, puis la désactiver pour télécharger le journal.
- **Signaler un problème** : joignez le rapport de diagnostic (les 3 points du lieu → **Télécharger les diagnostics**, le numéro de lieu y est masqué) à une [issue](https://github.com/johnjohn-11/hydropannes/issues).

## Crédits

Données fournies par [Hydro-Québec](https://www.hydroquebec.com/) via l'API publique d'Info-pannes. Merci à [@nxor](https://github.com/nxor) et [@MivraMe](https://github.com/MivraMe), dont la solution à base de template sensors a inspiré cette intégration.

Licence MIT, voir [LICENSE](LICENSE). Les contributions sont les bienvenues par issue ou pull request.
