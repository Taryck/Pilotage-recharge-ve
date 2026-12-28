"""Cross-repository regression: use the REAL simulator model and the real controller.

Run with CHARGING_SIMULATOR_PATH pointing at the simulator checkout. No HA
installation is required: the service adapter only maps HA entity commands
onto the simulator's actual methods. The HA smoke tests cover the real WS/API.
"""
import asyncio
import importlib.util
import os
from pathlib import Path
import random
import sys

import pytest

from test_controller import setup, PHASES


def load_model():
    source=os.environ.get("CHARGING_SIMULATOR_PATH")
    if not source:
        pytest.skip("Set CHARGING_SIMULATOR_PATH to the simulator checkout for the paired regression")
    path=Path(source)/"custom_components"/"charging_station_simulator"/"model.py"
    spec=importlib.util.spec_from_file_location("paired_parking_model",path)
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)
    return module


def connect(controller, hass, stations, parking, sparse=False):
    if sparse:
        class Reader:
            def read_live(self, entity_id):
                if entity_id.startswith("sensor.installation_"):
                    return {"current_a": parking.totals()[entity_id[-2:]]}
                if entity_id.startswith("sensor."):
                    sid, phase = entity_id[7:].rsplit("_", 1)
                    if sid in stations:
                        return {"current_a": stations[sid].current()[phase]}
                if entity_id.startswith("number.") and entity_id[7:] in stations:
                    c = stations[entity_id[7:]]
                    return {"current_a": c.setpoint, "attributes": {
                        "simulator_active_phases": list(c.active_phases),
                        "simulator_vehicle_demand_a": c.vehicle_demand,
                        "simulator_expected_draw_a": c.expected_draw,
                        "simulator_session_state": c.state, "step": 1}}
                return None
        hass.data = {"charging_station_simulator_live_readers": {"paired-test": Reader()}}

    def publish():
        for sid,c in stations.items():
            hass.states.set("number."+sid,c.setpoint,{"simulator_active_phases":list(c.active_phases),
                            "simulator_vehicle_demand_a":c.vehicle_demand,
                            "simulator_expected_draw_a": c.expected_draw, "simulator_session_state": c.state,
                            "step": 1, "unit_of_measurement":"A"})
            hass.states.set("select."+sid,"Charging" if c.state=="charging" else "Stopped")
            for phase,value in c.current().items():
                if not sparse:
                    hass.states.set("sensor."+sid+"_"+phase,value)
        for phase,value in parking.totals().items():
            if not sparse:
                hass.states.set("sensor.installation_"+phase,value)
    calls=[]
    async def service(domain,service,data,*,blocking):
        if domain in ("logbook","persistent_notification"):
            return
        sid=data["entity_id"].split(".",1)[1]
        c=stations[sid]
        if service=="set_value":
            assert c.set_current(data["value"]), (sid,data)
        elif service=="select_option":
            if data["option"]=="Charging":
                assert c.start(), (sid,c.state)
            else:
                c.stop()
        else:
            raise AssertionError((domain,service,data))
        calls.append((sid,service,data.copy()))
        publish()
    hass.services.async_call=service
    return publish, calls


@pytest.mark.parametrize("seed", [12, 42, 91])
@pytest.mark.parametrize("sparse", [False, True])
def test_paired_20_chargers_stable_after_perturbations(seed, sparse):
    module = load_model()

    async def run():
        controller,hass,subs,_,tasks,_=setup(20,limit=60)
        controller.entry.data.update(simulator_entry_id="paired-test", ack_timeout=6)
        controller._request_evaluation=lambda: None
        parking=module.Parking(count=20,multiplier=30,seed=seed,
                               limits=dict.fromkeys(PHASES,60.),trip_delay=15)
        parking.random_parking(20,random.Random(seed))
        stations=dict(zip(subs,parking.chargers))
        for sid,c in stations.items():
            subs[sid].data.update(max_current=c.hardware_max,min_current=c.hardware_min)
            c.target_kwh=120  # sufficient duration for several minutes of real time
            assert c.start()
        publish, calls = connect(controller, hass, stations, parking, sparse=sparse)
        clock=asyncio.get_running_loop().time()
        recorded=[]
        for tick in range(800):
            age=tick*.5
            background=(8,10,12) if age<60 or age>=120 else (28,15,20)
            parking.base_currents=dict(zip(PHASES,background))
            publish()
            await controller._run_once(clock+age)
            await asyncio.gather(*tasks,return_exceptions=False)
            tasks.clear()
            parking.tick(.5)
            totals=parking.totals()
            recorded.append((age,totals))
            assert not parking.tripped, (age,totals)
            if age>15 and not 60<=age<75:
                assert max(totals.values())<=60.5,(age,totals)
        events=list(controller.dashboard_audit)
        assert not any(e["event"] in ("ack_timeout","command_error") for e in events), events
        assert any(e["event"]=="overload" for e in events)
        assert any(e["event"]=="overload_cleared" for e in events)
        assert any(e["event"]=="command" and e["action"]=="restore" for e in events)
        # Whole-amp commands, conservative nominal forecasts and negative
        # measurement jitter can leave a small absolute margin. Check sustained
        # utilization alongside absence of trips and recovery after completion.
        averages = {phase: sum(totals[phase] for _, totals in recorded[-100:]) / 100 for phase in PHASES}
        for phase, average in averages.items():
            assert 58 <= average < 60, (seed, phase, average)
        recovery=[e for e in events if e["event"]=="command" and e["action"] in ("start","restore","prepare_restart")]
        print(f"seed {seed}: {len(calls)} accepted changes, {len(recovery)} recovery actions, "
              f"phase means={ {p:round(a,2) for p,a in averages.items()} }, peak stable={max(max(t.values()) for _,t in recorded[-100:]):.2f} A")
    asyncio.run(run())


@pytest.mark.parametrize("sparse", [False, True])
def test_paired_reallocates_after_vehicles_complete_without_reserving_idle_setpoints(sparse):
    module = load_model()

    async def run():
        controller,hass,subs,_,tasks,_=setup(5,limit=60)
        controller.entry.data.update(simulator_entry_id="paired-test", ack_timeout=6)
        controller._request_evaluation=lambda: None
        parking=module.Parking(count=5,multiplier=30,seed=5,
                              limits=dict.fromkeys(PHASES,60.),trip_delay=15)
        parking.base_currents=dict.fromkeys(PHASES,11.3)
        for c, phase in zip(parking.chargers[:3], PHASES):
            c.hardware_max=48
            c.configure(mode=phase, demand=48, target=120)
            assert c.start()
        short=parking.chargers[3]
        short.configure(mode="tri", demand=32, target=2)
        assert short.start()
        inactive=parking.chargers[4]
        inactive.hardware_max=48
        inactive.configure(mode="tri", demand=48, target=1)
        inactive.setpoint=48
        inactive.delivered_kwh=1
        inactive.state="complete"
        stations=dict(zip(subs,parking.chargers))
        for sid,c in stations.items():
            subs[sid].data.update(max_current=c.hardware_max,min_current=c.hardware_min)
        done_id=list(stations)[-1]
        controller.runtime.snapshots[done_id]={"initial_current_a":48, "initial_command":"Charging",
            "initial_phase_currents_a":dict.fromkeys(PHASES,48), "stopped_by_module":True}
        publish,calls=connect(controller,hass,stations,parking,sparse=sparse)
        clock=asyncio.get_running_loop().time()
        saw_reduction=False
        for tick in range(500):
            publish()
            await controller._run_once(clock+tick*.5)
            await asyncio.gather(*tasks)
            tasks.clear()
            parking.tick(.5)
            if short.state=="charging" and all(c.setpoint<48 for c in parking.chargers[:3]):
                saw_reduction=True
            assert not parking.tripped
        assert saw_reduction
        assert short.state=="complete", short
        assert all(c.state=="charging" and c.setpoint>=47.9 for c in parking.chargers[:3])
        assert inactive.state=="complete" and done_id not in controller.runtime.snapshots
        assert not any(sid==done_id for sid,_,_ in calls)
        assert any(e["event"]=="command" and e["action"]=="restore" for e in controller.dashboard_audit)
        assert not any(e["event"] in ("ack_timeout","command_error") for e in controller.dashboard_audit)
        print("Completion: 3 mono EVs restored to", [c.setpoint for c in parking.chargers[:3]], "A; completed EVs never restarted.")

    asyncio.run(run())
