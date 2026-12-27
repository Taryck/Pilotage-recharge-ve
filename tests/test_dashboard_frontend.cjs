/* Browser test of the actual web component against a fake HA WebSocket. */
const assert = require("node:assert/strict");
const path = require("node:path");
const {version} = require("../custom_components/ev_load_manager/manifest.json");
const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch({
    ...(process.env.CHROMIUM_EXECUTABLE ? {executablePath:process.env.CHROMIUM_EXECUTABLE} : {}),
    headless:true,
  });
  const errors = [];
  try {
    const page = await browser.newPage({viewport:{width:1600,height:1040}});
    page.on("pageerror",err=>errors.push(err.message));
    await page.setContent('<style>body{margin:0;background:#f3f5f8}aside.shell{width:240px;position:fixed;inset:0 auto 0 0;background:white;border-right:1px solid #ddd;padding:24px;box-sizing:border-box;font:16px Arial;color:#333}article.shell{margin-left:240px}</style><aside class="shell">Home Assistant<hr>Pilotage VE</aside><article class="shell"></article>');
    // Home Assistant loads the module before it creates the element.
    await page.addScriptTag({path:path.resolve(__dirname,"../custom_components/ev_load_manager/frontend/panel.js"),type:"module"});
    await page.evaluate(()=>customElements.whenDefined("ev-load-manager-panel"));
    // The host may also attach the element before hass is available. The
    // startup state and a WebSocket failure must not result in a blank panel.
    await page.evaluate(()=>{
      const panel=document.createElement("ev-load-manager-panel");
      document.querySelector("article.shell").appendChild(panel);
    });
    await page.getByText("Chargement du tableau de bord…",{exact:true}).waitFor();
    assert.ok(await page.getByText("v"+version,{exact:true}).isVisible());
    assert.ok(await page.getByRole("button",{name:"Paramétrage"}).isDisabled());
    await page.evaluate(()=>{
      document.querySelector("ev-load-manager-panel").hass={language:"fr",callWS:async()=>{throw new Error("WebSocket indisponible");}};
    });
    await page.getByText("WebSocket indisponible",{exact:true}).waitFor();
    await page.evaluate(()=>{
      document.querySelector("ev-load-manager-panel").hass={language:"fr",callWS:async()=>[]};
    });
    await page.getByText("Aucune installation configurée.",{exact:true}).waitFor();
    assert.equal(await page.getByText("WebSocket indisponible",{exact:true}).count(),0);
    assert.ok(await page.evaluate(()=>{
      const panel=document.querySelector("ev-load-manager-panel");
      panel.remove();
      return panel.timer===null && panel.resizeObserver===null;
    }));
    assert.deepEqual(errors,[]);
    await page.evaluate(version=>{
      const now=Date.now();
      const charger=(i)=>({
        id:"charger_"+i,name:"Parking simulé – Borne "+String(i+1).padStart(2,"0"),
        setpoint:i===2?12:16,saved_initial_current_a:i===2?16:null,
        min_current_a:6,max_current_a:32,setpoint_entity:"number.borne_"+i,
        control_entity:"select.borne_"+i,start_value:"Charging",stop_value:"Stopped",
        command:"Charging",active:true,stopped_by_module:false,pending:null,modified:i===2,
        l1_entity:i%3===0?"sensor.borne_"+i+"_l1":null,
        l2_entity:i%3===1?"sensor.borne_"+i+"_l2":null,
        l3_entity:i%3===2?"sensor.borne_"+i+"_l3":null,
        l1_current_a:i%3===0&&i<12?12:0,l2_current_a:i%3===1&&i<12?12:0,
        l3_current_a:i%3===2&&i<12?12:0,
      });
      const entry={
        id:"simulation",name:"Recharge VE · Test Parking simulé",simulated:true,
        backend_version:version,limit_entity:null,limit_candidates:["sensor.shared_limit"],source_candidates:["sensor.lixee_irms1","sensor.ev_sim_total_l1","sensor.ev_sim_total_l2","sensor.ev_sim_total_l3","sensor.house_l1","sensor.house_l2","sensor.house_l3"],
        simulator_outputs:{l1:"sensor.ev_sim_total_l1",l2:"sensor.ev_sim_total_l2",l3:"sensor.ev_sim_total_l3"},
        phase_entities:{l1:"sensor.lixee_irms1",l2:"sensor.ev_sim_total_l2",l3:"sensor.ev_sim_total_l3"},
        l1_current_a:70,l2_current_a:51,l3_current_a:48,
        l1_threshold_a:60,l2_threshold_a:60,l3_threshold_a:60,
        rows:Array.from({length:20},(_,i)=>charger(i)),history_stream:"stream1",history_seq:60,
        recent_regulation_events:[
          {time:new Date(now-30000).toISOString(),event:"overload",total:{l1:70},limits:{l1:60},excess:{l1:10}},
          {time:new Date(now-25000).toISOString(),event:"calculation_step",charger:"Borne 03",before_a:16,after_a:15,phases:["l1"]},
          {time:new Date(now-20000).toISOString(),event:"calculation_result",targets:{"Borne 03":12},remaining:{l1:0}},
          {time:new Date(now-10000).toISOString(),event:"command",charger:"Borne 03",action:"reduce",target:12},
          {time:new Date(now-5000).toISOString(),event:"acknowledged",charger:"Borne 03",action:"reduce",target:12}
        ]
      };
      entry.operational_events=entry.recent_regulation_events.filter(e=>e.event!=="calculation_step");
      const physical={...structuredClone(entry),id:"real",name:"Installation maison",simulated:false,rows:[],history_stream:"real-stream",history_seq:2,operational_events:[],recent_regulation_events:[],phase_entities:{l1:"sensor.house_l1",l2:"sensor.house_l2",l3:"sensor.house_l3"}};
      const makePoint=(i)=>({seq:i,time:now-(60-i)*5000,total:[i<35?55+Math.sin(i*.27)*16:43+Math.sin(i*.27)*5,44+Math.sin(i*.18)*10,43+Math.sin(i*.1)*8],
        limit:[i<40?60:55,60,60],chargers:Object.fromEntries(entry.rows.map((c,index)=>[c.id,[0,1,2].map(phase=>index%3===phase&&index<12?Math.max(0,i<15?i*.8:11+(index%4)*.3-Math.sin(i*.17)):0)]))});
      const points=Array.from({length:60},(_,i)=>makePoint(i+1));
      points[24].total[0]=null;points[24].chargers.charger_0[0]=null; // explicit gap
      window.entries=[entry,physical];window.points=points;window.commands=[];
      const panel=document.createElement("ev-load-manager-panel");
      if (!(panel instanceof customElements.get("ev-load-manager-panel")) || !panel.shadowRoot) {
        throw new Error("Custom panel construction failed: expected an upgraded element with Shadow DOM");
      }
      window.api={language:"fr",callWS:async msg=>{
        window.commands.push(msg);
        if(msg.type.endsWith("/dashboard"))return structuredClone(window.entries);
        const e=window.entries.find(x=>x.id===msg.entry);
        if(msg.type.endsWith("/history")){
          const all=e.id==="simulation"?window.points:[{seq:1,time:now-5000,total:[21,13,16],limit:[30,30,30],chargers:{}},{seq:2,time:now,total:[22,15,16],limit:[30,30,30],chargers:{}}];
          const reset=msg.stream!==e.history_stream||msg.after===undefined;
          return structuredClone({stream:e.history_stream,seq:e.history_seq,reset,window_minutes:30,sample_seconds:5,points:reset?all:all.filter(p=>p.seq>msg.after)});
        }
        if(msg.type.endsWith("/configure_limit_source")){e.limit_entity=msg.entity;if(msg.entity)for(const p of ["l1","l2","l3"])e[p+"_threshold_a"]=49;return {};}
        if(msg.type.endsWith("/configure_sources")){e.phase_entities=msg.sources;return {};}
        if(msg.type.endsWith("/manual")){
          if(msg.kind==="limit"){for(const p of msg.target==="all"?["l1","l2","l3"]:[msg.target])e[p+"_threshold_a"]=msg.value;return {};}
          if(msg.value===7)throw {code:"invalid_setpoint",message:"rejected"};
          const c=e.rows.find(c=>c.id===msg.target);
          c.setpoint=msg.value;c.pending={action:"reduce",target:msg.value};return {};
        }
      }};
      // Match HA's native create → assign props → append sequence.
      Object.assign(panel,{hass:window.api,panel:{config:{}},narrow:false,route:{path:"/ev-load-manager",prefix:""}});
      document.querySelector("article.shell").appendChild(panel);
    },version);
    await page.getByText("Pilotage recharge VE",{exact:true}).waitFor();
    await page.waitForFunction(()=>document.querySelector("ev-load-manager-panel").shadowRoot.querySelectorAll("svg path.total").length>=3);
    assert.equal(await page.locator("svg.graph-svg").count(),3);
    assert.ok(await page.locator("svg path.limit").count()>=3);
    assert.ok(await page.locator("svg path.area").count()>6);
    assert.equal(await page.locator("tbody").last().locator("tr").count(),20);
    assert.equal(await page.locator(".metric.over").count(),1);
    assert.equal(await page.locator("tr.modified").count(),1);
    const colors=await page.locator(".station .swatch").evaluateAll(nodes=>nodes.map(n=>n.style.background));
    assert.equal(new Set(colors).size,20);
    assert.ok(await page.locator(".graph").first().getByText("Mesures indisponibles",{exact:false}).isVisible());
    assert.match(await page.locator(".audit-list .event").first().innerText(),/Commande confirmée/);
    assert.equal(await page.locator(".audit-list .event").count(),4);
    await page.getByLabel("Calculs détaillés").check();
    await page.getByText("Étape virtuelle",{exact:true}).waitFor();
    await page.getByLabel("Calculs détaillés").uncheck();
    const source=page.getByRole("combobox",{name:"Capteur de courant général L1",exact:true});
    assert.equal(await source.inputValue(),"sensor.lixee_irms1");
    assert.ok(await page.getByRole("button",{name:"Enregistrer les sources",exact:true}).isDisabled());
    await page.getByRole("button",{name:"Utiliser les sorties du simulateur",exact:true}).click();
    assert.equal(await source.inputValue(),"sensor.ev_sim_total_l1");
    await page.getByRole("button",{name:"Enregistrer les sources",exact:true}).click();
    await page.waitForFunction(()=>window.entries[0].phase_entities.l1==="sensor.ev_sim_total_l1");
    await page.getByRole("button",{name:"Paramétrage"}).click();
    assert.ok(await page.locator(".settings .mapping").getByText("sensor.ev_sim_total_l1",{exact:true}).isVisible());
    assert.ok(await page.getByText("number.borne_2",{exact:true}).isVisible());
    assert.equal(await page.getByRole("link",{name:"Ajouter une borne"}).getAttribute("href"),"/config/integrations/integration/ev_load_manager");
    await page.getByRole("button",{name:"Fermer",exact:true}).click();
    const limit=page.getByRole("spinbutton",{name:"Limite L1 (A)",exact:true});
    await limit.fill("58");
    // A server refresh and new historical sample must not overwrite edits in progress.
    await page.evaluate(()=>{
      const entry=window.entries[0];entry.l1_current_a=64;entry.history_seq++;
      const last=window.points.at(-1);window.points.push({...structuredClone(last),seq:61,time:last.time+5000,total:[64,50,48]});
    });
    await page.locator(".metric").first().getByText("64,0 A",{exact:true}).waitFor();
    assert.equal(await limit.inputValue(),"58");
    await page.waitForFunction(()=>window.commands.some(m=>m.type.endsWith("/history")&&m.after===60));
    await page.locator(".metric").first().getByRole("button",{name:"Appliquer"}).click();
    await page.waitForFunction(()=>window.entries[0].l1_threshold_a===58);
    await page.getByText("Limite enregistrée. Régulation relancée.",{exact:true}).waitFor();
    const common=page.getByRole("spinbutton",{name:"Valeur fixe commune (A)",exact:true});
    await common.fill("56");
    await common.press("Enter");
    await page.waitForFunction(()=>["l1","l2","l3"].every(p=>window.entries[0][p+"_threshold_a"]===56));
    const limitSource=page.getByRole("combobox",{name:"Source de la limite",exact:true});
    await limitSource.selectOption("sensor.shared_limit");
    await page.getByRole("button",{name:"Enregistrer la source de limite",exact:true}).click();
    await page.getByText("Limite imposée par une entité.",{exact:true}).waitFor();
    assert.ok(await limit.isDisabled()&&await common.isDisabled());
    await limitSource.selectOption("");
    await page.getByRole("button",{name:"Enregistrer la source de limite",exact:true}).click();
    await page.waitForFunction(()=>window.entries[0].limit_entity===null);
        const tableRow=page.locator("tr").filter({hasText:"Parking simulé – Borne 03"}).last();
    const consigne=tableRow.getByRole("spinbutton");
    await consigne.fill("7");await tableRow.getByRole("button",{name:"Appliquer"}).click();
    await page.getByText("Consigne hors limites configurées.",{exact:true}).waitFor();
    await consigne.fill("10");await tableRow.getByRole("button",{name:"Appliquer"}).click();
    await page.waitForFunction(()=>window.entries[0].rows[2].setpoint===10);
    await tableRow.getByText("En attente",{exact:true}).waitFor();
    assert.ok(await consigne.isDisabled());
    await page.getByRole("combobox",{name:"Installation"}).selectOption("real");
    await page.locator(".subheading").getByText("Installation maison",{exact:true}).waitFor();
    await page.getByText("Aucune borne configurée.",{exact:true}).waitFor();
    assert.equal(await page.locator("svg path.area:not(.other)").count(),0);
    await page.getByRole("combobox",{name:"Installation"}).selectOption("simulation");
    await page.locator(".metric").first().getByText("64,0 A",{exact:true}).waitFor();
    await page.evaluate(()=>{window.api.language="en";document.querySelector("ev-load-manager-panel").hass=window.api;});
    await page.getByText("EV charging manager",{exact:true}).waitFor();
    assert.ok(await page.getByRole("button",{name:"Apply",exact:true}).first().isVisible());
    assert.equal(await page.getByRole("button",{name:"Appliquer",exact:true}).count(),0);
    await page.evaluate(()=>{window.api.language="fr";document.querySelector("ev-load-manager-panel").hass=window.api;});
    await page.getByText("Pilotage recharge VE",{exact:true}).waitFor();
    if(process.env.DASHBOARD_SCREENSHOT){await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:process.env.DASHBOARD_SCREENSHOT});}
    await page.setViewportSize({width:390,height:844});
    await page.evaluate(()=>{document.querySelector("aside.shell").remove();document.querySelector("article.shell").style.marginLeft="0"});
    assert.ok(await page.locator(".scroll").evaluate(el=>el.scrollWidth>el.clientWidth));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1));
    assert.deepEqual(errors,[]);
    console.log("Dashboard browser test passed: native construction, startup, recovery, version, real curves, history cursor, 20 chargers, journal, controls, configuration, languages and mobile.");
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
