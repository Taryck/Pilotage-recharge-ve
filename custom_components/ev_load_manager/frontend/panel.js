class Dashboard extends HTMLElement {
 set hass(v){this._hass=v;}
 connectedCallback(){this.timer=setInterval(()=>this.refresh(),1500);this.refresh();}
 disconnectedCallback(){clearInterval(this.timer);}
 node(tag,text,parent){const n=document.createElement(tag);n.textContent=text;parent.append(n);return n;}
 edit(parent,e,kind,target,value){const input=this.node("input","",parent);input.type="number";input.value=value??"";input.step="0.1";const b=this.node("button","Appliquer / Apply",parent);b.onclick=async()=>{try{if(input.value==="")return;await this._hass.callWS({type:"ev_load_manager/manual",entry:e.id,kind,target,value:Number(input.value)});b.blur();this.refresh();}catch(err){alert(err.message||String(err));}};}
 async refresh(){if(!this._hass||this.busy||this.contains(document.activeElement))return;this.busy=true;try{
 const data=await this._hass.callWS({type:"ev_load_manager/dashboard"});this.replaceChildren();this.style.cssText="display:block;padding:20px";
 for(const e of data){const s=this.node("section","",this);this.node("h2",e.name,s);
 for(const p of ["l1","l2","l3"]){const limit=e[p+"_threshold_a"],total=e[p+"_current_a"];this.node("p",p.toUpperCase()+" : "+total+" / "+limit+" A",s);
 this.edit(s,e,"limit",p,limit);
 const bar=this.node("div","",s);bar.style.cssText="display:flex;height:24px;position:relative;background:#ddd";
 const scale=Math.max(1,limit,total||0,e.rows.reduce((a,c)=>a+Math.max(0,c[p+"_current_a"]||0),0));
 e.rows.forEach((c,i)=>{const n=this.node("div","",bar);n.style.width=Math.max(0,c[p+"_current_a"]||0)/scale*100+"%";n.style.background="hsl("+((i*137.5)%360)+" 65% 45%)";n.title=c.name;});
 const line=this.node("div","",bar);line.style.cssText="position:absolute;height:100%;border-left:3px solid red;left:"+limit/scale*100+"%";}
 e.rows.forEach((c,i)=>{const n=this.node("p",c.name+" | "+c.setpoint+" A | initial "+(c.saved_initial_current_a??"—")+" | "+(c.stopped_by_module?"Stopped":"")+" | "+["l1","l2","l3"].map(p=>c[p+"_current_a"]).join(" / ")+" A",s);this.edit(n,e,"setpoint",c.id,c.setpoint);n.style.borderLeft="8px solid hsl("+((i*137.5)%360)+" 65% 45%)";});
 this.node("h3","Journal / Audit",s);for(const a of e.recent_regulation_events.slice().reverse())this.node("pre",JSON.stringify(a),s);
 }}catch(e){this.replaceChildren();this.node("p",String(e),this);}finally{this.busy=false;}}
}
customElements.define("ev-load-manager-panel",Dashboard);
