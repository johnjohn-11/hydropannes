# Hydro-Pannes

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![GitHub Release](https://img.shields.io/github/release/johnjohn-11/hydropannes.svg)](https://github.com/johnjohn-11/hydropannes/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![HA Version](https://img.shields.io/badge/Home%20Assistant-2026.9%2B-blue.svg)](https://www.home-assistant.io/)

🇫🇷 [Version française](README.md)

Home Assistant integration that tracks Hydro-Québec service for one or more consumption locations: current outages, planned service interruptions and the estimated restoration time. It shows the same information as the [Info-pannes](https://pannes.hydroquebec.com/pannes/) site.

> ⚠️ **This integration is not affiliated with Hydro-Québec.** If something goes wrong, open an [issue on GitHub](https://github.com/johnjohn-11/hydropannes/issues). Do not contact Hydro-Québec customer service.

## Features

- 🔌 Current outages, major outages and gradual service restoration, as on Info-pannes
- 🔧 Intervention step, cause, addresses affected and estimated restoration time
- 📅 Planned service interruptions, also in a Home Assistant calendar
- 📍 Several locations, each with its own device
- ⚡ Polls every 60 seconds during an outage, every 3 minutes otherwise
- 🔔 `hydropannes_data_changed` event on every data change

## Installation

### Marketplace (recommended)

[![Open in the Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=johnjohn-11&repository=hydropannes&category=integration)

Or in the Marketplace, built into Home Assistant since 2026.11: the **Add from link** tab, enter `https://github.com/johnjohn-11/hydropannes` as the **GitHub link** with the **Integration** type, install "Hydro-Pannes", then restart Home Assistant. Adding a repository needs a connected GitHub account.

With Home Assistant 2026.9 or 2026.10 and HACS: the 3 dots at the top right → **Custom repositories**, add the same address with the **Integration** category.

### Manual installation

Download `hydropannes.zip` from the latest [release](https://github.com/johnjohn-11/hydropannes/releases/latest), extract its content into `config/custom_components/hydropannes/`, then restart Home Assistant.

## Configuration

[![Add the integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=hydropannes)

Or **Settings** → **Devices & services** → **+ Add integration** → "Hydro-Pannes". Two ways to find the location:

- **Search by address**: postal code, civic number and, if any, apartment. If several locations match, pick the right one from the list. The address is only used to find the number and is not stored.
- **Enter the number**: the 10-digit consumption location number (see the [domo-quebec guide](https://github.com/domo-quebec/domo-quebec/blob/main/hydro-quebec/configuration_info-panne.md) to find it).

Then give the location a **name** ("Home", "Cottage"). Repeat for each location.

- **Rename a location**: the 3 dots next to the location → **Rename**. Existing entity IDs do not change.
- **Fix the number**: the 3 dots → **Reconfigure**. Entities and history are kept.

## Entities

Entity IDs follow the location name and the entity names in your Home Assistant language. The examples below use a location named `home` with Home Assistant in English.

| Entity | Description |
|--------|-------------|
| Outage info | Overall service status (see the states below) |
| Intervention status | Intervention step, with a `description` attribute |
| Restoration | Restoration step: being assessed, expected or under review |
| Cause | Cause of the outage, with `description` and `code_cause` attributes |
| Urgency level | Normal or major outage |
| Addresses affected | Number of addresses affected (`arrondi` attribute: the site's wording, such as "150 or less") |
| Start date | Start of the outage or interruption |
| End date | Actual or estimated end (`fin_estimee_min` attribute when Hydro-Québec gives a range) |
| Time until restoration | Time left until the estimated restoration |
| Duration | Outage duration in seconds |
| Last update | Last data update *(disabled by default)* |
| Consumption location | Consumption location number, to tell locations apart in the logs *(diagnostic, disabled by default)* |
| Service status (binary sensor) | `on` during an outage or a planned interruption under way |
| Planned intervention (binary sensor) | `on` when a planned interruption is upcoming or under way. Its attributes give `debut`, `fin`, `duree_prevue`, the fallback slot `report_debut` / `report_fin` shown as "In case of postponement", and `interruptions_suivantes`. For an interruption of 8 hours or more, when Hydro-Québec announces a gradual restoration, `reprise_graduelle_possible` is `true` and `fin_au_plus_tard` gives the end up to 5 hours later, as on the site |
| Planned interruptions (calendar) | Planned interruptions that are not cancelled, shown in the Calendar panel |

The `description` and `arrondi` attribute texts follow the Home Assistant language (French or English).

### States

In automations, use the state (`states()`). The translated label comes from `state_translated()`. States are the same in every language.

**Outage info**: `aucune_panne`, `panne_en_cours`, `panne_majeure`, `reprise_graduelle`, `service_retabli`, `interruption_planifiee_en_cours`, `interruption_planifiee_a_venir`, `interruption_planifiee_terminee`, `interruption_planifiee_annulee`, `interruption_planifiee_reportee`. For a cancelled or postponed interruption, the `raison_annulation` attribute gives the reason. The `dernier_changement` attribute gives the time of the last state change seen since startup.

**Intervention status**: `evaluation_travaux`, `equipe_designee`, `travaux_en_cours`, `travaux_par_priorite`, `retablissement_en_evaluation`, `retablissement_prevu`, `fin_non_determinee`, `reprise_graduelle`, `service_retabli`, `interruption_planifiee_a_venir`, `interruption_planifiee_reportee`, `interruption_planifiee_annulee`.

**Restoration**: `en_evaluation`, `prevu`, `en_revision`.

**Urgency level**: `normal`, `panne_majeure`.

**Cause**: one of the 23 Info-pannes causes, such as `foudre`, `vents_violents`, `dommages_vegetation` or `indeterminee`. The full list is in the entity's `options` attribute.

## Automation examples

<details>
<summary><b>Notify on an outage</b></summary>

```yaml
triggers:
  - trigger: state
    entity_id: sensor.home_outage_info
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
  - action: notify.mobile_app_your_phone
    data:
      title: "⚡ Power outage"
      message: >
        {% set fin = as_timestamp(states('sensor.home_end_date'), 0) %}
        Cause: {{ state_translated('sensor.home_cause') if states('sensor.home_cause') != 'unknown' else 'not known yet' }}.
        Estimated restoration: {{ fin | timestamp_custom('%H:%M') if fin else 'being assessed' }}.
```

</details>

<details>
<summary><b>Reminder the day before a planned interruption</b></summary>

```yaml
triggers:
  - trigger: time
    at: "20:00:00"
actions:
  - action: calendar.get_events
    target:
      entity_id: calendar.home_planned_interruptions
    data:
      start_date_time: "{{ today_at() + timedelta(days=1) }}"
      end_date_time: "{{ today_at() + timedelta(days=2) }}"
    response_variable: agenda
  - repeat:
      # Leaves out an interruption that starts before tomorrow and is not over yet.
      for_each: "{{ agenda['calendar.home_planned_interruptions'].events | selectattr('start', 'ge', (now() + timedelta(days=1)).strftime('%Y-%m-%d')) | list }}"
      sequence:
        - action: notify.mobile_app_your_phone
          data:
            title: "📅 Planned interruption tomorrow"
            message: >
              From {{ as_timestamp(repeat.item.start) | timestamp_custom('%H:%M') }}
              to {{ as_timestamp(repeat.item.end) | timestamp_custom('%H:%M') }}.
```

</details>

<details>
<summary><b>Service restored</b></summary>

```yaml
triggers:
  - trigger: state
    entity_id: sensor.home_outage_info
    to: service_retabli
    not_from:
      - unknown
      - unavailable
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: "✅ Service restored"
      message: >
        {% set s = (states('sensor.home_duration') | float(0) * {'min': 60, 'h': 3600, 'd': 86400}.get(state_attr('sensor.home_duration', 'unit_of_measurement'), 1)) | round | int %}
        {% set m = (s / 60) | round | int %}
        ⏱️ Duration: {{ 'unknown' if not s else s ~ ' s' if s < 60 else m ~ ' min' if m < 60 else m // 60 ~ ' h ' ~ m % 60 ~ ' min' }}
        ⚠️ Cause: {{ state_translated('sensor.home_cause') if states('sensor.home_cause') != 'unknown' else 'not known' }}
```

</details>

<details>
<summary><b>Planned interruption cancelled or postponed</b></summary>

```yaml
triggers:
  - trigger: state
    entity_id: sensor.home_outage_info
    to:
      - interruption_planifiee_annulee
      - interruption_planifiee_reportee
    not_from:
      - unknown
      - unavailable
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: "{{ '🚫' if trigger.to_state.state == 'interruption_planifiee_annulee' else '📅' }} {{ state_translated('sensor.home_outage_info') }}"
      message: >
        {% set reasons = {
          'planification_modifiee': 'Work schedule changed',
          'travaux_deja_realises': 'Work already done',
          'demande_tiers': 'Changed at the request of a third party',
          'conditions_meteorologiques': 'Weather conditions',
          'autres_travaux_urgents': 'Other urgent work'} %}
        {% set reason = state_attr('sensor.home_outage_info', 'raison_annulation') %}
        📝 Reason: {{ reasons.get(reason, reason) if reason else 'not given' }}
```

</details>

<details>
<summary><b>End time changed during an outage</b></summary>

```yaml
triggers:
  - trigger: state
    entity_id: sensor.home_end_date
    not_from:
      - unavailable
    not_to:
      - unknown
      - unavailable
    # Let the outage sensor update before the condition is checked
    for:
      seconds: 1
conditions:
  - condition: state
    entity_id: sensor.home_outage_info
    state:
      - panne_en_cours
      - panne_majeure
      - reprise_graduelle
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: "🕐 New restoration time"
      message: >
        {{ as_timestamp(trigger.from_state.state) | timestamp_custom('%H:%M') if trigger.from_state.state != 'unknown' else "Under assessment" }}
        → {{ as_timestamp(trigger.to_state.state) | timestamp_custom('%H:%M') }}
```

</details>

## Notification blueprint

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fjohnjohn-11%2Fhydropannes%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fhydropannes%2Fnotifications.yaml)

Sends a notification on each change of a location's Outage info state (outage, major outage, restoration, planned interruption announced, started, ended, cancelled or postponed), with the start, end, cause, work step and affected addresses. Optionally, it also warns of a new step, a new end time or a change in the number of affected addresses during an outage. A change that happened while the data was unavailable is notified once it is back. The texts are in French.

## Tracker card

The integration ships a dashboard card laid out like the Info-pannes tracker: the status of the location, the intervention steps during an outage or a planned interruption, the start, the expected end, the cause, the affected addresses and the next planned interruption.

```yaml
type: custom:hydropannes-card
entity: sensor.home_outage_info
```

`entity` is the Info-pannes sensor of the location. The other entities are found on the same device. `title` replaces the device name shown at the top of the card.

## Card example

A Markdown card shown only during an outage or a planned interruption:

<details>
<summary><b>YAML</b></summary>

```yaml
type: markdown
visibility:
  - condition: state
    entity: sensor.home_outage_info
    state_not: aucune_panne
  - condition: state
    entity: sensor.home_outage_info
    state_not: unavailable
content: >
  {% set etat = states('sensor.home_outage_info') %}
  {% set emojis = {'panne_en_cours': '❌', 'panne_majeure': '🚨',
    'reprise_graduelle': '🔁', 'service_retabli': '✅',
    'interruption_planifiee_a_venir': '📅', 'interruption_planifiee_en_cours': '🔧',
    'interruption_planifiee_terminee': '✅', 'interruption_planifiee_annulee': '🚫',
    'interruption_planifiee_reportee': '📅'} %}
  {% set debut = as_timestamp(states('sensor.home_start_date'), 0) %}
  {% set fin = as_timestamp(states('sensor.home_end_date'), 0) %}

  ## {{ emojis.get(etat, '⚡') }} {{ state_translated('sensor.home_outage_info') }}

  🕐 **Start**: {{ debut | timestamp_custom('%d/%m %H:%M') if debut else 'Unknown' }}

  ⏳ **Estimated end**: {{ fin | timestamp_custom('%d/%m %H:%M') if fin else 'Unknown' }}

  {% if has_value('sensor.home_cause') %}⚠️ **Cause**: {{ state_translated('sensor.home_cause') }}{% endif %}

  {% if has_value('sensor.home_intervention_status') %}🚧 **Status**: {{ state_translated('sensor.home_intervention_status') }}{% endif %}

  {% if has_value('sensor.home_addresses_affected') %}🏠 **Affected addresses**: {{ states('sensor.home_addresses_affected') }}{% endif %}
```

</details>

## `hydropannes_data_changed` event

Fired whenever a location's data changes, with `entry_id`, `lieu_consommation`, `timestamp` and the full payload in `data`. Useful to log changes. The first poll after a start fires nothing.

## Known limitations

- The integration reads the public API of the Info-pannes site, which is not documented. Hydro-Québec can change it without notice. A card then appears in **Repairs**.
- The calendar only shows the interruptions the API still lists. Hydro-Québec drops an interruption some time after it ends, and it then disappears from the calendar.
- The gradual restoration the site announces during an ongoing outage is not covered yet.
- Attribute and calendar texts are in French, or in English when Home Assistant is set to another language.

## Uninstalling

1. **Settings** → **Devices & services** → "Hydro-Pannes".
2. For each location: the 3 dots → **Delete**.
3. With the Marketplace or HACS: uninstall "Hydro-Pannes" there. Otherwise: delete the `config/custom_components/hydropannes` folder.
4. Restart Home Assistant.

## Troubleshooting

- **The number is rejected**: it must have exactly 10 digits.
- **Entities are unavailable**: the Hydro-Québec API does not answer or answered in an unexpected format. The error message is in the logs, and a card appears in **Repairs** if the API structure changed.
- **Debug logging**: on the integration page, the 3 dots → **Enable debug logging**. Reproduce the problem, then disable it to download the log.
- **Report a problem**: attach the diagnostics report (the location's 3 dots → **Download diagnostics**, the location number is masked in it) to an [issue](https://github.com/johnjohn-11/hydropannes/issues).

## Credits

Data provided by [Hydro-Québec](https://www.hydroquebec.com/) through the public Info-pannes API. Thanks to [@nxor](https://github.com/nxor) and [@MivraMe](https://github.com/MivraMe), whose template-sensor solution inspired this integration.

MIT license, see [LICENSE](LICENSE). Contributions are welcome through issues or pull requests.
