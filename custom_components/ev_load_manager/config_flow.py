"""UI configuration for an installation and its charge points."""
from __future__ import annotations

from typing import Any
from math import ceil, floor, isfinite
from types import MappingProxyType
from uuid import uuid4
from homeassistant.config_entries import ConfigEntryState, ConfigSubentry

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

from .phase_config import simulator_outputs, simulator_charger_matches, validate_sources, validate_limit_entity, current_candidates, limit_candidates

from .const import (
    CONF_CHARGER_NAME, CONF_CONTROL, CONF_CURRENT_PREFIX, CONF_MAX,
    CONF_MIN, CONF_SETPOINT, CONF_START, CONF_STOP, CONF_THRESHOLD_PREFIX,
    DOMAIN, PHASES, SUBENTRY_TYPE_CHARGER, CONF_LIMIT_REVISION, CONF_LIMIT_ENTITY,
    CONF_ACK_TIMEOUT, CONF_CONTROL_INTERVAL, CONF_SETTLE_DELAY,
    DEFAULT_ACK_TIMEOUT, DEFAULT_CONTROL_INTERVAL,
    DEFAULT_SETTLE_DELAY,
)


def _current_selector(candidates=None):
    if candidates is None:
        # Unchanged charger subentry configuration.
        return selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor"))
    return selector.EntitySelector(selector.EntitySelectorConfig(
        domain="sensor", include_entities=candidates, **({} if candidates else {"device_class": "current"})))


def _entity_selector():
    return selector.EntitySelector(selector.EntitySelectorConfig(
        domain=["select", "input_select", "switch", "input_boolean", "number", "input_number"]
    ))


def _setpoint_selector():
    return selector.EntitySelector(
        selector.EntitySelectorConfig(domain=["number", "input_number"])
    )


def _threshold_selector():
    return selector.NumberSelector(
        selector.NumberSelectorConfig(min=1, max=10000, step=1, mode="box", unit_of_measurement="A")
    )


def _limit_entity_field(hass, defaults):
    selected = defaults.get(CONF_LIMIT_ENTITY)
    candidates = limit_candidates(hass)
    return {vol.Optional(CONF_LIMIT_ENTITY, description={"suggested_value": selected} if selected else {}):
            selector.EntitySelector(selector.EntitySelectorConfig(
                domain=["sensor", "number", "input_number"], include_entities=candidates,
                **({} if candidates else {"device_class": "current"})))}


def _finite_number(value):
    value = float(value)
    if not isfinite(value):
        raise vol.Invalid("Value must be finite")
    return value


def _valid_thresholds(values):
    return all(isfinite(float(values[CONF_THRESHOLD_PREFIX + p]))
               and float(values[CONF_THRESHOLD_PREFIX + p]).is_integer()
               and 1 <= float(values[CONF_THRESHOLD_PREFIX + p]) <= 10000
               for p in PHASES)


def _default_tuning() -> dict:
    return {
        CONF_ACK_TIMEOUT: DEFAULT_ACK_TIMEOUT,
        CONF_CONTROL_INTERVAL: DEFAULT_CONTROL_INTERVAL,
        CONF_SETTLE_DELAY: DEFAULT_SETTLE_DELAY,
    }


def _tuning_fields(defaults: dict[str, Any]) -> dict:
    """Per-installation timing controls."""
    return {
        vol.Required(CONF_ACK_TIMEOUT, default=defaults.get(CONF_ACK_TIMEOUT, DEFAULT_ACK_TIMEOUT)):
            vol.All(_finite_number, vol.Range(min=1.0, max=120.0)),
        vol.Required(CONF_CONTROL_INTERVAL, default=defaults.get(CONF_CONTROL_INTERVAL, DEFAULT_CONTROL_INTERVAL)):
            vol.All(_finite_number, vol.Range(min=0.2, max=30.0)),
        vol.Required(CONF_SETTLE_DELAY, default=defaults.get(CONF_SETTLE_DELAY, DEFAULT_SETTLE_DELAY)):
            vol.All(_finite_number, vol.Range(min=0.0, max=30.0)),
    }


def _charger_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    d = defaults or {}
    fields = {
        vol.Required(CONF_CHARGER_NAME, default=d.get(CONF_CHARGER_NAME, "")): str,
        vol.Required(CONF_SETPOINT, default=d.get(CONF_SETPOINT, vol.UNDEFINED)):
            _setpoint_selector(),
        vol.Required(CONF_CONTROL, default=d.get(CONF_CONTROL, vol.UNDEFINED)):
            _entity_selector(),
        vol.Required(CONF_START, default=d.get(CONF_START, "")): str,
        vol.Required(CONF_STOP, default=d.get(CONF_STOP, "")): str,
        vol.Required(CONF_MIN, default=d.get(CONF_MIN, 6)):
            selector.NumberSelector(selector.NumberSelectorConfig(min=0, max=1000, step=1, mode="box", unit_of_measurement="A")),
        vol.Required(CONF_MAX, default=d.get(CONF_MAX, 32)):
            selector.NumberSelector(selector.NumberSelectorConfig(min=0, max=1000, step=1, mode="box", unit_of_measurement="A")),
    }
    for phase in PHASES:
        key = f"{CONF_CURRENT_PREFIX}{phase}"
        fields[vol.Optional(key, default=d[key] if d.get(key) else vol.UNDEFINED)] = _current_selector()
    return vol.Schema(fields)


def _validate_charger(hass, data: dict[str, Any]) -> str | None:
    if not all(isinstance(data[k], (int, float)) and isfinite(data[k]) for k in (CONF_MIN, CONF_MAX)) or not 0 <= ceil(data[CONF_MIN]) <= floor(data[CONF_MAX]) <= 1000:
        return "invalid_limits"
    if not data[CONF_START].strip() or not data[CONF_STOP].strip():
        return "missing_command_value"
    if data[CONF_START] == data[CONF_STOP]:
        return "same_command_values"
    if not data[CONF_SETPOINT].startswith(("number.", "input_number.")):
        return "invalid_limits"
    entity_id = data[CONF_CONTROL]
    if not entity_id.startswith(("select.", "input_select.", "switch.", "input_boolean.", "number.", "input_number.")):
        return "unsupported_control_domain"
    state = hass.states.get(entity_id)
    if entity_id.startswith("select.") and state is not None:
        options = state.attributes.get("options", [])
        if data[CONF_START] not in options or data[CONF_STOP] not in options:
            return "invalid_select_option"
    if entity_id.startswith(("switch.", "input_boolean.")):
        if {data[CONF_START], data[CONF_STOP]} != {"on", "off"}:
            return "invalid_boolean_values"
    return None


class EvLoadManagerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Create the electrical installation."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors = {}
        if user_input is not None:
            candidates = set(current_candidates(self.hass))
            if any(user_input.get(CONF_CURRENT_PREFIX+p) not in candidates for p in PHASES):
                errors["base"] = "invalid_sources"
            elif not _valid_thresholds(user_input):
                errors["base"] = "invalid_threshold"
            elif not validate_limit_entity(self.hass, user_input.get(CONF_LIMIT_ENTITY)):
                errors[CONF_LIMIT_ENTITY] = "invalid_limit_entity"
            else:
                # Normal manual configuration has no fixed unique ID.
                return self.async_create_entry(title="Gestion de recharge VE", data=user_input)
        schema = {}
        for phase in PHASES:
            schema[vol.Required(f"{CONF_CURRENT_PREFIX}{phase}")] = _current_selector(current_candidates(self.hass))
            schema[vol.Required(f"{CONF_THRESHOLD_PREFIX}{phase}", default=30.0)] = _threshold_selector()
        schema.update(_limit_entity_field(self.hass, user_input or {}))
        schema.update(_tuning_fields({}))
        return self.async_show_form(step_id="user", data_schema=vol.Schema(schema), errors=errors)

    async def async_step_import(self, user_input: dict[str, Any]) -> FlowResult:
        """Explicitly provision or update a simulator-owned installation.

        This step is only invoked by the simulator after the user confirms
        its own options flow. NEVER modify a manually configured entry.
        """
        if (
            user_input.get("origin") != "charging_station_simulator"
            or not (simulator_id := user_input.get("simulator_entry_id"))
            or not isinstance(simulator_id, str)
            or not isinstance(user_input.get("simulator_chargers"), list)
            or not 1 <= len(user_input["simulator_chargers"]) <= 100
        ):
            return self.async_abort(reason="invalid_import")

        unique_id = f"simulator_{simulator_id}"
        await self.async_set_unique_id(unique_id)
        try:
            config = {
                key: user_input[key]
                for phase in PHASES
                for key in (f"{CONF_CURRENT_PREFIX}{phase}",
                            f"{CONF_THRESHOLD_PREFIX}{phase}")
            }
        except KeyError:
            return self.async_abort(reason="invalid_import")
        try:
            if any(
                not 0.1 <= float(config[f"{CONF_THRESHOLD_PREFIX}{phase}"]) <= 10000
                for phase in PHASES
            ):
                return self.async_abort(reason="invalid_import")
        except (ValueError, TypeError, KeyError):
            return self.async_abort(reason="invalid_import")
        expected_sources = simulator_outputs(self.hass, simulator_id)
        if not expected_sources or not all(expected_sources.values()) or any(
            config[CONF_CURRENT_PREFIX + p] != expected_sources[p] for p in PHASES
        ):
            return self.async_abort(reason="invalid_import")
        # Marker used to identify test configurations. Keep this in the entry
        # so that a later import can NEVER overwrite a real installation.
        config["simulator_entry_id"] = simulator_id
        config.update(_default_tuning())
        name = str(user_input.get("simulator_name", "Simulated parking"))
        incoming = []
        seen = set()
        for charger in user_input["simulator_chargers"]:
            if not isinstance(charger, dict):
                return self.async_abort(reason="invalid_import")
            key = charger.get("simulator_key")
            if not isinstance(key, str) or not key.startswith(
                f"charging_station_simulator:{simulator_id}:"
            ) or key in seen:
                return self.async_abort(reason="invalid_import")
            seen.add(key)
            data = {k: v for k, v in charger.items() if k != "simulator_key"}
            try:
                if not simulator_charger_matches(self.hass, simulator_id, key, data) or _validate_charger(self.hass, data) is not None:
                    return self.async_abort(reason="invalid_import")
            except (KeyError, ValueError, TypeError):
                return self.async_abort(reason="invalid_import")
            incoming.append((key, data))

        existing_entry = next(
            (entry for entry in self.hass.config_entries.async_entries(DOMAIN)
             if entry.unique_id == unique_id),
            None,
        )
        if existing_entry is None:
            return self.async_create_entry(
                title=f"Recharge VE - Test {name}", data=config,
                subentries=[
                    {
                        "subentry_type": SUBENTRY_TYPE_CHARGER,
                        "title": data[CONF_CHARGER_NAME],
                        "unique_id": key,
                        "data": data,
                    }
                    for key, data in incoming
                ],
            )

        # Protection against any accidental match with a manual entry.
        if existing_entry.data.get("simulator_entry_id") != simulator_id:
            return self.async_abort(reason="invalid_import")
        # Reimport through the public HA subentry APIs. Preserve existing
        # site configuration (including effective overrides); refresh only
        # simulator source mappings and imported charger wiring.
        entries = self.hass.config_entries
        was_loaded = existing_entry.state == ConfigEntryState.LOADED
        if was_loaded and not await entries.async_unload(existing_entry.entry_id):
            return self.async_abort(reason="sync_failed")
        try:
            existing = {
                sub.unique_id: sub for sub in existing_entry.subentries.values()
                if sub.subentry_type == SUBENTRY_TYPE_CHARGER
            }
            source_mapping = {CONF_CURRENT_PREFIX + p: config[CONF_CURRENT_PREFIX + p] for p in PHASES}
            # The options override data: refresh both, without resetting limits.
            entries.async_update_entry(
                existing_entry, data={**config, **existing_entry.data, **source_mapping},
                options={**existing_entry.options, **source_mapping},
            )
            for key, data in incoming:
                old = existing.get(key)
                if old is not None:
                    entries.async_update_subentry(existing_entry, old, data=data,
                                                  title=data[CONF_CHARGER_NAME])
                else:
                    entries.async_add_subentry(existing_entry, ConfigSubentry(
                        data=MappingProxyType(data), subentry_type=SUBENTRY_TYPE_CHARGER,
                        title=data[CONF_CHARGER_NAME], unique_id=key,
                    ))
        finally:
            reloaded = not was_loaded or await entries.async_setup(existing_entry.entry_id)
        return self.async_abort(reason="already_configured" if reloaded else "sync_failed")

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return EvLoadManagerOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry):
        return {SUBENTRY_TYPE_CHARGER: ChargerSubentryFlow}


class EvLoadManagerOptionsFlow(config_entries.OptionsFlow):
    """Edit installation phase entities and thresholds."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors = {}
        if user_input is not None:
            sources = {p: user_input[CONF_CURRENT_PREFIX + p] for p in PHASES}
            error = validate_sources(self.hass, self.config_entry, sources)
            previous = {**self.config_entry.data, **self.config_entry.options}.get(CONF_LIMIT_ENTITY)
            if error is None and not _valid_thresholds(user_input):
                error = "invalid_threshold"
            if error is None and not validate_limit_entity(self.hass, user_input.get(CONF_LIMIT_ENTITY), previous):
                error = "invalid_limit_entity"
            if error is None:
                # Native options explicitly supersede dashboard limit overrides.
                return self.async_create_entry(
                    title="", data={**self.config_entry.options, **user_input, CONF_LIMIT_ENTITY: user_input.get(CONF_LIMIT_ENTITY), CONF_LIMIT_REVISION: uuid4().hex}
                )
            errors["base"] = error
        d = {**self.config_entry.data, **self.config_entry.options}
        runtime = getattr(self.config_entry, "runtime_data", None)
        controller = getattr(runtime, "controller", None)
        if controller is not None:
            d.update(controller.manual_limits)
        d.update(user_input or {})
        expected = simulator_outputs(self.hass, self.config_entry.data.get("simulator_entry_id"))
        if expected is not None:
            d.update({CONF_CURRENT_PREFIX + p: entity for p, entity in expected.items() if entity})
        schema = {}
        for phase in PHASES:
            key = f"{CONF_CURRENT_PREFIX}{phase}"
            schema[vol.Required(key, default=d.get(key, vol.UNDEFINED))] = _current_selector([expected[phase]] if expected and expected.get(phase) else current_candidates(self.hass))
            key = f"{CONF_THRESHOLD_PREFIX}{phase}"
            schema[vol.Required(key, default=d.get(key, 30.0))] = _threshold_selector()
        schema.update(_limit_entity_field(self.hass, d))
        schema.update(_tuning_fields(d))
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema), errors=errors)


class ChargerSubentryFlow(config_entries.ConfigSubentryFlow):
    """Add or edit a charger."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            error = ("simulator_sources" if self._get_entry().data.get("simulator_entry_id")
                     else _validate_charger(self.hass, user_input))
            if not error:
                return self.async_create_entry(title=user_input[CONF_CHARGER_NAME], data=user_input)
            return self.async_show_form(step_id="user", data_schema=_charger_schema(user_input), errors={"base": error})
        return self.async_show_form(step_id="user", data_schema=_charger_schema())

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None):
        existing = self._get_reconfigure_subentry()
        if user_input is not None:
            simulator_id = self._get_entry().data.get("simulator_entry_id")
            error = ("simulator_sources" if simulator_id and not simulator_charger_matches(
                self.hass, simulator_id, existing.unique_id, user_input) else _validate_charger(self.hass, user_input))
            if not error:
                return self.async_update_reload_and_abort(
                    self._get_entry(), existing,
                    title=user_input[CONF_CHARGER_NAME], data=user_input,
                )
            return self.async_show_form(step_id="reconfigure", data_schema=_charger_schema(user_input), errors={"base": error})
        return self.async_show_form(step_id="reconfigure", data_schema=_charger_schema(dict(existing.data)))
