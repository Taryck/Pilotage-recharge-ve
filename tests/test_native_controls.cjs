// Real HA frontend integration test, launched by ha_smoke.py with a temporary local token.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const mode=process.env.HA_NATIVE_MODE;
const selector=mode==="manager"?"ev-load-manager-panel":"charging-station-simulator-panel";
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROMIUM_EXECUTABLE?{executablePath:process.env.CHROMIUM_EXECUTABLE}:{}),headless:true});
 try {
  const page=await browser.newPage({viewport:{width:1600,height:1000}});
  const errors=[];
  const waitValue=async(locator,value)=>{
    for(let i=0;i<100;i++){
      if(await locator.evaluate(el=>el.value)===value)return;
      await page.waitForTimeout(100);
    }
    assert.equal(await locator.evaluate(el=>el.value),value);
  };
  page.on("pageerror",err=>{errors.push(err.message);console.log("Browser:",err.stack||err.message);});
  await page.addInitScript(tokens=>{
      localStorage.setItem("hassTokens",JSON.stringify({...tokens,expires:Date.now()+tokens.expires_in*1000}));
    },JSON.parse(process.env.HA_NATIVE_TOKENS));
  page.on("websocket",ws=>{
    const commands={};
    ws.on("framesent",({payload})=>{try{const m=JSON.parse(payload);if(m.id)commands[m.id]=m.type;}catch{}});
    ws.on("framereceived",({payload})=>{try{const m=JSON.parse(payload);if(m.error?.code==="unknown_command")console.log("Missing HA command:",commands[m.id]);}catch{}});
  });
  await page.goto(process.env.HA_NATIVE_URL+"/"+(mode==="manager"?"ev-load-manager":"charging-station-simulator"));
  const dashboard=page.locator(selector);
  await dashboard.waitFor({timeout:45000});
  const source=dashboard.locator("ha-entity-picker").first();
  await source.locator("ha-picker-field").waitFor({timeout:25000});
  const info=await source.evaluate(el=>({tag:el.localName,candidates:el.includeEntities.length,allowed:el.allowCustomEntity,excluded:el.includeEntities.includes("sensor.native_wrong_unit"),selected:el.value}));
  console.log("Native source control:",info);
  assert.ok(info.candidates>=500);
  assert.equal(info.allowed,false);
  assert.equal(info.excluded,false);
  await source.locator("ha-picker-field").click();
  const search=source.locator("ha-picker-combo-box ha-textfield input");
  await search.waitFor({timeout:10000});
  await search.fill("sensor.native_wrong_unit");
  await page.waitForTimeout(500);
  assert.equal(await source.locator("ha-combo-box-item").filter({hasText:"native_wrong_unit"}).count(),0);
  await search.fill("Native garage 495");
  await source.locator("ha-combo-box-item").filter({hasText:"Native garage 495"}).first().waitFor({timeout:10000});
  await page.waitForTimeout(1800);
  assert.equal(await search.inputValue(),"Native garage 495");
  await source.locator("ha-combo-box-item").filter({hasText:"Native garage 495"}).first().click();
  await waitValue(source,"sensor.native_current_495");
  console.log("Native entity search works");
  if(mode==="manager"){
    const modeControl=dashboard.locator("ha-selector-button_toggle");
    await modeControl.waitFor({timeout:15000});
    const number=dashboard.locator("ha-selector-number");
    await number.locator("ha-textfield input").waitFor();
    assert.equal(await number.evaluate(el=>el.selector.number.unit_of_measurement),"A");
    await modeControl.getByText("Number",{exact:true}).or(modeControl.getByText("Nombre",{exact:true})).waitFor();
    await number.locator("ha-textfield input").fill("56");
    await waitValue(number,56);
    const unit=dashboard.locator("ha-selector-select");
    await unit.locator("ha-select").click();
    await unit.getByText("mA",{exact:true}).click();
    await waitValue(number,56000);
    assert.equal(await number.evaluate(el=>el.selector.number.unit_of_measurement),"mA");
    await modeControl.getByText("Entity",{exact:true}).or(modeControl.getByText("Entité",{exact:true})).click();
    const limit=dashboard.locator("ha-entity-picker").nth(3);
    await limit.locator("ha-picker-field").waitFor({timeout:5000});
    assert.ok(!(await number.isVisible()));
    assert.ok((await limit.evaluate(el=>el.includeEntities)).includes("sensor.native_current_495"));
    await limit.locator("ha-picker-field").click();
    const limitSearch=limit.locator("ha-picker-combo-box ha-textfield input");
    await limitSearch.fill("Native garage 495");
    await limit.locator("ha-combo-box-item").filter({hasText:"Native garage 495"}).first().click();
    await waitValue(limit,"sensor.native_current_495");
    console.log("Native Number / Entity toggle works");
    await dashboard.getByRole("button",{name:/^(Paramétrage|Settings)$/}).click();
    await dashboard.getByRole("button",{name:/Nouvelle stratégie|New strategy/}).click();
    const template=dashboard.locator("ha-selector-template");
    await template.waitFor({timeout:15000});
    const editor=template.locator("ha-code-editor");
    await editor.waitFor({state:"attached",timeout:15000});
    assert.match(await template.evaluate(el=>el.value),/title: Nouveau titre/);
    console.log("Native Home Assistant Jinja editor works");

  }
  assert.deepEqual(errors,[]);
  console.log("Real Home Assistant native controls passed");
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
