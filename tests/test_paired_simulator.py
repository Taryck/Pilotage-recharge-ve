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


@pytest.mark.parametrize("seed", [12, 42, 91])
def test_paired_20_chargers_stable_after_perturbations(seed):
    source=os.environ.get("CHARGING_SIMULATOR_PATH")
    if not source:
        pytest.skip("Set CHARGING_SIMULATOR_PATH to the simulator checkout for the paired regression")
    path=Path(source)/"custom_components"/"charging_station_simulator"/"model.py"
    spec=importlib.util.spec_from_file_location("paired_parking_model",path)
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)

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
        def publish():
            for sid,c in stations.items():
                hass.states.set("number."+sid,c.setpoint,{"simulator_active_phases":list(c.active_phases),
                                "simulator_vehicle_demand_a":c.vehicle_demand,
                                "simulator_expected_draw_a": c.expected_draw,"unit_of_measurement":"A"})
                hass.states.set("select."+sid,"Charging" if c.state=="charging" else "Stopped")
                for phase,value in c.current().items():
                    hass.states.set("sensor."+sid+"_"+phase,value)
            for phase,value in parking.totals().items():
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
        assert any(e["event"]=="command" and e["action"]=="start" for e in events)
        assert any(e["event"]=="command" and e["action"]=="restore" for e in events)
        assert max(max(totals.values()) for _,totals in recorded[-100:])>=48
        recovery=[e for e in events if e["event"]=="command" and e["action"] in ("start","restore","prepare_restart")]
        print(f"seed {seed}: {len(calls)} accepted changes, {len(recovery)} recovery actions, "
              f"final totals={recorded[-1][1]}, peak stable={max(max(t.values()) for _,t in recorded[-100:]):.2f} A")
    asyncio.run(run())
