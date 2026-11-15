/* ===================== Interior Ideas =====================
   Needs these globals from the rest of the app:
     script.js : $, esc, toast, currentResult, attachRoomInteractions, renderEditor
     House3d.js: roomThemes, threeScenes, buildThreeHouse
   Public functions used by index.html / other files are unchanged:
     renderInteriors, ixFilter, ixRefresh, ixViewAll, ixMatchMyPlan, openInterior,
     closeInterior, applyInterior, clearInteriorThemes, applyThemesTo2D, ixMix, interiorThumb
   ========================================================== */

const INTERIOR_DESIGNS=[
  {id:"d1", title:"Warm Wood Living Lounge",      space:"Living Room", style:"Modern",       color:"Warm Wood",     bhk:[2,3], palette:{wall:"#f1e6d8",floor:"#b98b5e",furniture:"#8a6a4b",accent:"#c8553d"}, note:"Wood tones with one bold accent colour keep a living room warm without feeling crowded."},
  {id:"d2", title:"Traditional Column Living",    space:"Living Room", style:"Traditional",  color:"Terracotta",    bhk:[2,3], palette:{wall:"#f3e3cf",floor:"#a9714b",furniture:"#6f4a32",accent:"#b9472f"}, note:"Carved wood, warm walls and brass-toned accents give a classic Indian look."},
  {id:"d3", title:"Minimal Neutral Lounge",       space:"Living Room", style:"Minimal",      color:"Neutral Beige", bhk:[1,2], palette:{wall:"#f4f1ec",floor:"#d8c9b4",furniture:"#b9ad9b",accent:"#8d9a8a"}, note:"Low furniture, soft beige and plenty of open floor make small rooms feel larger."},
  {id:"d4", title:"Contemporary Ocean Living",    space:"Living Room", style:"Contemporary", color:"Ocean Blue",    bhk:[2,3], palette:{wall:"#e8f1f8",floor:"#c9b79c",furniture:"#35506b",accent:"#e0a33b"}, note:"Deep blue seating against light walls, balanced with a warm mustard accent."},
  {id:"d5", title:"Modern Custom Wood Bedroom",   space:"Bedroom",     style:"Modern",       color:"Warm Wood",     bhk:[1,2,3], palette:{wall:"#efe7dd",floor:"#b48a62",furniture:"#7b573b",accent:"#c9a27c"}, note:"A wood headboard wall and built-in storage keep the bedroom calm and tidy."},
  {id:"d6", title:"Sage Calm Bedroom",            space:"Bedroom",     style:"Minimal",      color:"Sage Green",    bhk:[1,2,3], palette:{wall:"#e9efe6",floor:"#d6c7b0",furniture:"#8aa08a",accent:"#f2d9b8"}, note:"Soft sage walls and light linen tones help a bedroom feel restful."},
  {id:"d7", title:"Blush Contemporary Bedroom",   space:"Bedroom",     style:"Contemporary", color:"Blush Pink",    bhk:[2,3], palette:{wall:"#f8e8e6",floor:"#cdb9a2",furniture:"#a8757a",accent:"#d9a5a0"}, note:"Muted blush with dark wood legs feels modern without being loud."},
  {id:"d8", title:"Traditional Wood & Rattan Dining", space:"Dining",  style:"Traditional",  color:"Sage Green",    bhk:[2,3], palette:{wall:"#dfe8da",floor:"#a9794f",furniture:"#6b4a30",accent:"#c9a56a"}, note:"A green half-wall, wooden table and cane chairs make the dining area inviting."},
  {id:"d9", title:"Beige Minimalist Dining",      space:"Dining",      style:"Minimal",      color:"Neutral Beige", bhk:[1,2,3], palette:{wall:"#f2eee8",floor:"#d9cbb6",furniture:"#a89b87",accent:"#4b5563"}, note:"Clean lines and a long table work well when dining is open to the living room."},
  {id:"d10",title:"Modern Charcoal Kitchen",      space:"Kitchen",     style:"Modern",       color:"Charcoal",      bhk:[2,3], palette:{wall:"#eef0f2",floor:"#9aa3ad",furniture:"#3b4450",accent:"#e0a33b"}, note:"Dark lower cabinets with light walls hide marks and keep the kitchen bright."},
  {id:"d11",title:"Warm Terracotta Kitchen",      space:"Kitchen",     style:"Traditional",  color:"Terracotta",    bhk:[1,2,3], palette:{wall:"#f6e6d6",floor:"#b9805a",furniture:"#a8563b",accent:"#f0c987"}, note:"Terracotta cabinets and warm tiles give a cosy, traditional kitchen."},
  {id:"d12",title:"Ocean Blue Bathroom",          space:"Bathroom",    style:"Contemporary", color:"Ocean Blue",    bhk:[1,2,3], palette:{wall:"#e3f0f7",floor:"#c4d3dd",furniture:"#6d8ca3",accent:"#ffffff"}, note:"Light blue tiles with white fittings keep a small bathroom fresh and clean."},
  {id:"d13",title:"Boho Style Balcony",           space:"Balcony",     style:"Contemporary", color:"Terracotta",    bhk:[2,3], palette:{wall:"#f4ebe0",floor:"#b98b5e",furniture:"#9c6b45",accent:"#d9703c"}, note:"Cane seating, hanging plants and warm cushions make a balcony a relaxing corner."},
  {id:"d14",title:"Minimal Green Balcony",        space:"Balcony",     style:"Minimal",      color:"Sage Green",    bhk:[1,2], palette:{wall:"#eef3ec",floor:"#cfc2ac",furniture:"#7f9a7f",accent:"#e9e2d3"}, note:"A small chair, a few plants and light colours suit a compact balcony."},
  /* added so the "Luxury" style filter and the "Luxury Villa" house style have designs */
  {id:"d15",title:"Charcoal & Gold Luxury Living",space:"Living Room", style:"Luxury",       color:"Charcoal",      bhk:[2,3], palette:{wall:"#efeae2",floor:"#cfc6b8",furniture:"#2f343b",accent:"#c9a45c"}, note:"Dark upholstery against warm stone-coloured walls, lifted by a few brass-gold accents."},
  {id:"d16",title:"Ivory & Gold Luxury Bedroom",  space:"Bedroom",     style:"Luxury",       color:"Neutral Beige", bhk:[2,3], palette:{wall:"#f4efe6",floor:"#d9cdb8",furniture:"#8c7a5b",accent:"#c9a45c"}, note:"A padded headboard in soft ivory tones with gold-toned details feels calm and refined."},
  {id:"d17",title:"Walnut & Marble Luxury Dining",space:"Dining",      style:"Luxury",       color:"Warm Wood",     bhk:[2,3], palette:{wall:"#f1ede6",floor:"#d8d2c8",furniture:"#4a3626",accent:"#b8985a"}, note:"A dark walnut table on a light marble-look floor gives the dining area a formal feel."}
];

const INTERIOR_TIPS={
  "Living Room":["Keep a clear path (about 3 ft) between the entrance and seating.","Place seating to catch natural light from the window wall.","Use one accent colour so the room stays balanced."],
  "Bedroom":["Keep the bed away from the door line where possible.","Add built-in storage along the shorter wall to save floor space.","Use warm, soft lighting rather than one bright light."],
  "Dining":["Leave about 3 ft behind each chair so people can move.","Keep the dining area close to the kitchen for easy serving.","A pendant light centred over the table defines the space."],
  "Kitchen":["Keep the sink, hob and fridge in an easy working triangle.","Use light upper cabinets so a small kitchen does not feel heavy.","Plan ventilation near the hob."],
  "Bathroom":["Keep wet and dry areas separate where possible.","Use anti-skid tiles on the floor.","Plan a small window or exhaust fan for ventilation."],
  "Balcony":["Use weather-resistant furniture and planters.","Keep railings clear for light and views.","Add a drain slope and waterproofing before decorating."]
};

/* General suggestions per room type and per style. They are guidance, not measurements. */
const INTERIOR_GUIDE={
  "Living Room":{furniture:["Three-seater sofa with one accent chair","Low coffee table","TV unit or media wall","Area rug under the seating"],lighting:["Warm ceiling lights on a dimmer","Floor lamp beside the sofa","Soft wall or cove lighting"]},
  "Bedroom":{furniture:["Bed with a headboard","Two bedside tables","Wardrobe along the shorter wall","Rug under the foot of the bed"],lighting:["Warm bedside lamps","Dimmable ceiling light","Reading light above the headboard"]},
  "Dining":{furniture:["Dining table with 4 to 6 chairs","Crockery unit or sideboard","Small plant or sideboard decor"],lighting:["Pendant light centred above the table","Warm accent light on the sideboard"]},
  "Kitchen":{furniture:["Straight or L-shaped counter","Overhead and base cabinets","Chimney above the hob","Optional breakfast counter if space allows"],lighting:["Bright task lighting over the counter","Under-cabinet strip light","Soft ceiling light"]},
  "Bathroom":{furniture:["Wall-hung or floor-standing WC","Wash basin with vanity storage","Shower area with a glass screen","Mirror cabinet"],lighting:["Moisture-rated ceiling light","Lit mirror or side lights"]},
  "Balcony":{furniture:["Two chairs and a small table","Planters along the railing","Weather-resistant storage bench"],lighting:["Warm string or wall lights","Solar lanterns"]}
};
const INTERIOR_FINISH={
  "Modern":{wall:"Matt paint in the palette's wall colour, with one wood or textured feature wall.",floor:"Engineered wood or large-format tile."},
  "Traditional":{wall:"Warm textured paint, with wood panelling or carved details.",floor:"Wood or terracotta-toned tile."},
  "Minimal":{wall:"Plain light matt walls with no heavy patterns.",floor:"Light wood or neutral large-format tile."},
  "Contemporary":{wall:"A soft base colour with one bolder feature wall.",floor:"Wood-look tile or light stone."},
  "Luxury":{wall:"Panelled or textured walls with metallic accents.",floor:"Marble-look or polished large-format tile."}
};

/* Names shown to the user; the stored values stay as they are in the data. */
const IX_LABEL={"Dining":"Dining Room","Minimal":"Minimalist"};
const ixLabel=v=>IX_LABEL[v]||v;
const IX_PLAN_STYLE={"Luxury Villa":"Luxury"};              /* wizard style -> design style */

const IX_SPACE_MATCH={
  "Living Room":/living/i, "Bedroom":/bed/i, "Dining":/dining/i,
  "Kitchen":/kitchen/i, "Bathroom":/bath/i, "Balcony":/balcon/i
};

const ixState={space:"All",style:"All",bhk:"All",color:"All",seed:0,selected:null,matchPlan:false,applied:{}};
let ixLastFocus=null;

function ixMix(hex,withHex,t){
  const a=hex.replace("#",""),b=withHex.replace("#","");
  const c=i=>Math.round(parseInt(a.substr(i,2),16)*(1-t)+parseInt(b.substr(i,2),16)*t);
  const h=n=>n.toString(16).padStart(2,"0");
  return "#"+h(c(0))+h(c(2))+h(c(4));
}

function interiorThumb(space,p){
  let s=`<svg viewBox="0 0 300 190" xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="xMidYMid slice" role="img" aria-label="${esc(space)} illustration">`;
  const dark=ixMix(p.furniture,"#000000",.25);
  if(space==="Balcony"){
    s+=`<rect width="300" height="190" fill="#d6ebf8"/><rect y="70" width="300" height="30" fill="#bcd9c4" opacity=".7"/>`;
  }else{
    s+=`<rect width="300" height="190" fill="${p.wall}"/>`;
  }
  s+=`<polygon points="0,135 300,135 300,190 0,190" fill="${p.floor}"/><rect y="131" width="300" height="5" fill="rgba(0,0,0,.12)"/>`;
  if(["Living Room","Bedroom","Dining"].includes(space)){
    s+=`<rect x="208" y="26" width="68" height="72" rx="3" fill="#d4eaf9" stroke="#ffffff" stroke-width="5"/><line x1="242" y1="26" x2="242" y2="98" stroke="#fff" stroke-width="3"/><line x1="208" y1="62" x2="276" y2="62" stroke="#fff" stroke-width="3"/>`;
  }
  if(space==="Living Room"){
    s+=`<ellipse cx="125" cy="165" rx="92" ry="13" fill="${p.accent}" opacity=".28"/>`;
    s+=`<rect x="42" y="80" width="140" height="34" rx="12" fill="${dark}"/><rect x="36" y="100" width="152" height="40" rx="12" fill="${p.furniture}"/>`;
    s+=`<rect x="56" y="92" width="26" height="22" rx="6" fill="${p.accent}"/><rect x="142" y="92" width="26" height="22" rx="6" fill="${ixMix(p.accent,"#ffffff",.35)}"/>`;
    s+=`<rect x="84" y="148" width="68" height="12" rx="4" fill="${dark}"/><rect x="92" y="158" width="4" height="8" fill="${dark}"/><rect x="140" y="158" width="4" height="8" fill="${dark}"/>`;
    s+=`<line x1="22" y1="60" x2="22" y2="138" stroke="${dark}" stroke-width="3"/><path d="M10 60 L34 60 L28 40 L16 40 Z" fill="${p.accent}"/>`;
    s+=`<rect x="70" y="30" width="46" height="32" rx="2" fill="#ffffff" stroke="${dark}" stroke-width="3"/><rect x="78" y="38" width="30" height="16" fill="${ixMix(p.accent,"#ffffff",.3)}"/>`;
  }else if(space==="Bedroom"){
    s+=`<rect x="58" y="60" width="156" height="58" rx="8" fill="${dark}"/>`;
    s+=`<rect x="50" y="104" width="172" height="40" rx="10" fill="#ffffff"/><rect x="50" y="122" width="172" height="26" rx="8" fill="${p.accent}"/>`;
    s+=`<rect x="64" y="94" width="48" height="18" rx="8" fill="#f3f4f6"/><rect x="160" y="94" width="48" height="18" rx="8" fill="#f3f4f6"/>`;
    s+=`<rect x="22" y="112" width="22" height="30" rx="3" fill="${p.furniture}"/><rect x="228" y="112" width="22" height="30" rx="3" fill="${p.furniture}"/>`;
    s+=`<rect x="26" y="98" width="14" height="14" rx="7" fill="${p.accent}"/>`;
    s+=`<rect x="70" y="26" width="40" height="26" rx="2" fill="#fff" stroke="${dark}" stroke-width="3"/>`;
  }else if(space==="Dining"){
    s+=`<line x1="150" y1="0" x2="150" y2="46" stroke="${dark}" stroke-width="2"/><path d="M128 64 L172 64 L162 46 L138 46 Z" fill="${p.accent}"/>`;
    s+=`<rect x="64" y="104" width="172" height="12" rx="4" fill="${p.furniture}"/><rect x="76" y="116" width="6" height="40" fill="${dark}"/><rect x="218" y="116" width="6" height="40" fill="${dark}"/>`;
    [[84,0],[124,0],[166,0],[206,0]].forEach(([x])=>{ s+=`<rect x="${x}" y="116" width="20" height="8" rx="3" fill="${p.accent}"/><rect x="${x+2}" y="124" width="4" height="30" fill="${dark}"/><rect x="${x+14}" y="124" width="4" height="30" fill="${dark}"/>`; });
    s+=`<rect x="130" y="94" width="40" height="10" rx="5" fill="#ffffff" opacity=".8"/>`;
  }else if(space==="Kitchen"){
    s+=`<rect x="10" y="18" width="190" height="46" rx="4" fill="${p.furniture}"/><line x1="73" y1="18" x2="73" y2="64" stroke="${dark}" stroke-width="2"/><line x1="137" y1="18" x2="137" y2="64" stroke="${dark}" stroke-width="2"/>`;
    s+=`<rect x="0" y="100" width="205" height="38" fill="${dark}"/><rect x="0" y="94" width="205" height="8" fill="#f8fafc"/>`;
    s+=`<rect x="50" y="88" width="46" height="6" rx="2" fill="#374151"/><circle cx="62" cy="91" r="3" fill="#9ca3af"/><circle cx="84" cy="91" r="3" fill="#9ca3af"/>`;
    s+=`<rect x="228" y="44" width="52" height="94" rx="4" fill="#e5e7eb" stroke="#cbd5e1" stroke-width="2"/><line x1="228" y1="84" x2="280" y2="84" stroke="#cbd5e1" stroke-width="2"/><rect x="270" y="56" width="4" height="22" rx="2" fill="#9ca3af"/>`;
    s+=`<rect x="110" y="84" width="14" height="10" fill="${p.accent}"/>`;
  }else if(space==="Bathroom"){
    s+=`<rect x="0" y="0" width="300" height="131" fill="${p.wall}"/>`;
    for(let x=0;x<300;x+=30){ s+=`<line x1="${x}" y1="0" x2="${x}" y2="131" stroke="rgba(0,0,0,.06)"/>`; }
    for(let y=0;y<131;y+=30){ s+=`<line x1="0" y1="${y}" x2="300" y2="${y}" stroke="rgba(0,0,0,.06)"/>`; }
    s+=`<rect x="24" y="104" width="136" height="38" rx="16" fill="#ffffff" stroke="${p.furniture}" stroke-width="3"/><rect x="40" y="96" width="14" height="10" rx="3" fill="#9ca3af"/>`;
    s+=`<rect x="196" y="36" width="54" height="66" rx="27" fill="#e0f2fe" stroke="${p.furniture}" stroke-width="4"/>`;
    s+=`<rect x="186" y="104" width="76" height="40" rx="4" fill="${p.furniture}"/><ellipse cx="224" cy="104" rx="26" ry="6" fill="#ffffff"/><rect x="221" y="88" width="6" height="16" fill="#9ca3af"/>`;
  }else if(space==="Balcony"){
    s+=`<rect y="92" width="300" height="5" fill="${dark}"/>`;
    for(let x=6;x<300;x+=14){ s+=`<rect x="${x}" y="92" width="3" height="43" fill="${dark}" opacity=".85"/>`; }
    s+=`<rect y="132" width="300" height="5" fill="${dark}"/>`;
    s+=`<line x1="40" y1="0" x2="40" y2="44" stroke="#6b7280"/><circle cx="40" cy="56" r="14" fill="#5b9a62"/><line x1="90" y1="0" x2="90" y2="34" stroke="#6b7280"/><circle cx="90" cy="46" r="12" fill="#6fae73"/><line x1="240" y1="0" x2="240" y2="50" stroke="#6b7280"/><circle cx="240" cy="62" r="15" fill="#4f8d57"/>`;
    s+=`<rect x="60" y="108" width="80" height="34" rx="14" fill="${p.furniture}"/><rect x="66" y="96" width="68" height="22" rx="10" fill="${dark}"/><rect x="82" y="112" width="28" height="14" rx="6" fill="${p.accent}"/>`;
    s+=`<rect x="170" y="126" width="34" height="8" rx="3" fill="${dark}"/><rect x="180" y="134" width="4" height="12" fill="${dark}"/><rect x="190" y="134" width="4" height="12" fill="${dark}"/>`;
    s+=`<rect x="236" y="116" width="28" height="30" rx="3" fill="${p.accent}"/><circle cx="250" cy="108" r="14" fill="#4f8d57"/>`;
  }
  return s+`</svg>`;
}

/* ---------- plan helpers ---------- */

function ixPlanRooms(){ return currentResult?(currentResult.data?.layout?.rooms||[]):[]; }
function ixRoomsFor(space){ const re=IX_SPACE_MATCH[space]; return re?ixPlanRooms().filter(r=>re.test(r.name||"")):[]; }
function ixPlanStyle(){
  const st=currentResult?.input?.style; if(!st) return null;
  const mapped=IX_PLAN_STYLE[st]||st;
  return INTERIOR_DESIGNS.some(d=>d.style===mapped)?mapped:null;
}
function ixScore(d){
  if(!currentResult) return 0;
  return (ixRoomsFor(d.space).length?2:0)+(ixPlanStyle()===d.style?1:0);
}

/* ---------- filtering ---------- */

function ixFilteredList(){
  let list=INTERIOR_DESIGNS.filter(d=>
    (ixState.space==="All"||d.space===ixState.space)&&
    (ixState.style==="All"||d.style===ixState.style)&&
    (ixState.color==="All"||d.color===ixState.color)&&
    (ixState.bhk==="All"||d.bhk.includes(Number(ixState.bhk)))
  );
  if(list.length&&ixState.seed){
    const k=ixState.seed%list.length;
    list=list.slice(k).concat(list.slice(0,k));
  }
  if(ixState.matchPlan&&currentResult){
    list=list.map((d,i)=>({d,i,s:ixScore(d)})).sort((a,b)=>b.s-a.s||a.i-b.i).map(x=>x.d);   /* stable: best fit first */
  }
  return list;
}

function ixFillSelect(id,values,label){
  const el=$(id); if(!el||el.options.length) return;
  el.innerHTML=[`<option value="All">${esc(label)}</option>`,...values.map(v=>`<option value="${esc(v.value)}">${esc(v.label)}</option>`)].join("");
}

function ixFilter(){
  ixState.space=$("ixSpace").value;
  ixState.style=$("ixStyle").value;
  ixState.bhk=$("ixBhk").value;
  ixState.color=$("ixColor").value;
  ixState.matchPlan=false;
  renderInteriors();
}

function ixRefresh(){ ixState.seed+=1; renderInteriors(); }

function ixViewAll(){
  Object.assign(ixState,{space:"All",style:"All",bhk:"All",color:"All",seed:0,matchPlan:false});
  ["ixSpace","ixStyle","ixBhk","ixColor"].forEach(id=>{ if($(id)) $(id).value="All"; });
  renderInteriors();
}

function ixMatchMyPlan(){
  if(!currentResult){toast("Generate a house plan first.");return;}
  const st=ixPlanStyle();
  ixState.style=st||"All";
  $("ixStyle").value=ixState.style;
  const b=Math.max(1,Math.min(3,Number(currentResult.input.bedrooms)||1));
  ixState.bhk=String(b); $("ixBhk").value=ixState.bhk;
  ixState.space="All"; $("ixSpace").value="All";
  ixState.color="All"; $("ixColor").value="All";
  ixState.matchPlan=true;
  renderInteriors();
  const shown=ixFilteredList().length;
  toast(shown?`Showing ${shown} idea${shown>1?"s":""} for a ${b} BHK ${ixLabel(st||currentResult.input.style)} plan, best fit first.`
             :`No designs match a ${b} BHK ${currentResult.input.style} plan yet. Try Show All.`);
}

/* ---------- selection ---------- */

function ixToggleSelect(id){
  ixState.selected=(ixState.selected===id)?null:id;
  document.querySelectorAll("#interiorGrid .ixp-card").forEach(card=>{
    const on=card.dataset.id===ixState.selected;
    card.classList.toggle("is-selected",on);
    const b=card.querySelector(".ixp-thumb"); if(b) b.setAttribute("aria-pressed",String(on));
  });
  ixUpdateStatus(ixFilteredList().length);
}

function ixUpdateStatus(shown){
  const el=$("ixStatus"); if(!el) return;
  const sel=INTERIOR_DESIGNS.find(d=>d.id===ixState.selected);
  const parts=[`Showing ${shown} of ${INTERIOR_DESIGNS.length} designs`];
  if(ixState.matchPlan&&currentResult) parts.push("sorted for your plan");
  if(sel) parts.push(`Selected: ${sel.title}`);
  el.textContent=parts.join("  ·  ");
}

/* ---------- grid ---------- */

function ixCardMarkup(d){
  const sel=ixState.selected===d.id;
  const rooms=ixRoomsFor(d.space);
  const hasPlan=!!currentResult;
  const fit=hasPlan&&rooms.length&&ixPlanStyle()===d.style;
  const applied=Object.values(ixState.applied).includes(d.id);
  const swatches=["wall","floor","furniture","accent"];
  const applyOff=!hasPlan||!rooms.length;
  const applyWhy=!hasPlan?"Generate a house plan first":(!rooms.length?`Your plan has no ${ixLabel(d.space).toLowerCase()}`:`Apply to ${rooms.length} room${rooms.length>1?"s":""}`);
  return `
    <article class="ixp-card${sel?" is-selected":""}" data-id="${d.id}">
      <button type="button" class="ixp-thumb" aria-pressed="${sel}" onclick="ixToggleSelect('${d.id}')"
        aria-label="${esc(d.title)}, ${esc(ixLabel(d.space))}, ${esc(ixLabel(d.style))} style. Press to ${sel?"deselect":"select"}.">
        ${interiorThumb(d.space,d.palette)}
        <span class="ixp-badge">${esc(ixLabel(d.style))}</span>
        ${applied?`<span class="ixp-flag ixp-flag-applied">Applied</span>`:(fit?`<span class="ixp-flag">Fits your plan</span>`:"")}
        <span class="ixp-check" aria-hidden="true">&#10003;</span>
      </button>
      <div class="ixp-body">
        <h3 class="ixp-title">${esc(d.title)}</h3>
        <div class="ixp-meta">
          <span class="ixp-room">${esc(ixLabel(d.space))}</span>
          <span class="ixp-swatches" role="img" aria-label="Palette: ${swatches.map(k=>d.palette[k]).join(", ")}">${swatches.map(k=>`<i style="background:${d.palette[k]}" title="${k} ${d.palette[k]}"></i>`).join("")}</span>
        </div>
        <div class="ixp-actions">
          <button type="button" class="ixp-btn ixp-btn-sm" onclick="openInterior('${d.id}')">View Details</button>
          <button type="button" class="ixp-btn ixp-btn-sm ixp-btn-primary" ${applyOff?"disabled":""} title="${esc(applyWhy)}" aria-label="Apply ${esc(d.title)} to my plan. ${esc(applyWhy)}" onclick="applyInterior('${d.id}')">Apply to My Plan</button>
        </div>
      </div>
    </article>`;
}

function renderInteriors(){
  const spaces=[...new Set(INTERIOR_DESIGNS.map(d=>d.space))];
  const styles=[...new Set(INTERIOR_DESIGNS.map(d=>d.style))];
  const colors=[...new Set(INTERIOR_DESIGNS.map(d=>d.color))];
  ixFillSelect("ixSpace",spaces.map(v=>({value:v,label:ixLabel(v)})),"All rooms");
  ixFillSelect("ixStyle",styles.map(v=>({value:v,label:ixLabel(v)})),"All styles");
  ixFillSelect("ixBhk",[1,2,3].map(v=>({value:String(v),label:`${v} BHK`})),"Any floor plan");
  ixFillSelect("ixColor",colors.map(v=>({value:v,label:v})),"All colours");

  const grid=$("interiorGrid"); if(!grid) return;
  const list=ixFilteredList();
  ixUpdateStatus(list.length);
  grid.removeAttribute("aria-busy");
  if(!list.length){
    grid.innerHTML=`<div class="ixp-empty"><h3>No designs match these filters</h3><p>Try a different combination, or press Show All.</p><button type="button" class="ixp-btn ixp-btn-primary" onclick="ixViewAll()">Show All</button></div>`;
    return;
  }
  grid.innerHTML=list.map(ixCardMarkup).join("");
}

/* ---------- details panel ---------- */

function openInterior(id){
  const d=INTERIOR_DESIGNS.find(x=>x.id===id); if(!d) return;
  const modal=$("interiorModal");
  ixLastFocus=document.activeElement;
  const tips=INTERIOR_TIPS[d.space]||[];
  const guide=INTERIOR_GUIDE[d.space]||{furniture:[],lighting:[]};
  const finish=INTERIOR_FINISH[d.style]||null;
  const rooms=ixRoomsFor(d.space);
  const li=a=>a.map(t=>`<li>${esc(t)}</li>`).join("");
  const hint=!currentResult?"Generate a house plan first to apply this design."
    :(rooms.length?`Choose the rooms to recolour. Only colours and style are applied; room sizes and positions do not change.`
                  :`Your current plan has no ${esc(ixLabel(d.space).toLowerCase())}, so this design can't be applied.`);
  $("interiorModalBody").innerHTML=`
    <button type="button" class="ixp-close" onclick="closeInterior()" aria-label="Close details">&times;</button>
    <div class="ixp-modal-art">${interiorThumb(d.space,d.palette)}</div>
    <div class="ixp-modal-info">
      <h3 id="ixModalTitle">${esc(d.title)}</h3>
      <div class="ixp-chips"><span>${esc(ixLabel(d.style))}</span><span>${esc(ixLabel(d.space))}</span><span>${esc(d.color)}</span><span>${d.bhk.join("/")} BHK</span></div>
      <p class="ixp-note-text">${esc(d.note)}</p>

      <h4>Colour palette</h4>
      <div class="ixp-palette">
        ${[["Walls","wall"],["Floor","floor"],["Furniture","furniture"],["Accent","accent"]].map(([n,k])=>`<div><i style="background:${d.palette[k]}"></i><b>${n}</b><small>${d.palette[k].toUpperCase()}</small></div>`).join("")}
      </div>

      <div class="ixp-cols">
        <div><h4>Furniture suggestions</h4><ul>${li(guide.furniture)}</ul></div>
        <div><h4>Lighting ideas</h4><ul>${li(guide.lighting)}</ul></div>
      </div>
      ${finish?`<h4>Wall and flooring</h4><ul><li><b>Walls:</b> ${esc(finish.wall)}</li><li><b>Flooring:</b> ${esc(finish.floor)}</li></ul>`:""}
      ${tips.length?`<h4>Planning tips</h4><ul>${li(tips)}</ul>`:""}

      <h4>Apply to your plan</h4>
      ${rooms.length?`<div class="ixp-rooms" role="group" aria-label="Rooms to apply this design to">${rooms.map((r,i)=>`<label><input type="checkbox" name="ixRoom" value="${esc(r.name||"")}" checked> ${esc(r.name||"Room")}</label>`).join("")}</div>`:""}
      <p class="ixp-hint">${hint}</p>
      <div class="ixp-modal-actions">
        <button type="button" class="ixp-btn ixp-btn-primary" ${(!currentResult||!rooms.length)?"disabled":""} onclick="applyInterior('${d.id}')">Apply Design</button>
        <button type="button" class="ixp-btn" onclick="closeInterior()">Close</button>
      </div>
      <small class="ixp-fine">Illustrations are conceptual colour and layout ideas, not final interior designs.</small>
    </div>`;
  modal.classList.remove("ixp-hidden");
  const first=modal.querySelector(".ixp-close"); if(first) first.focus();
}

function closeInterior(){
  const m=$("interiorModal"); if(!m||m.classList.contains("ixp-hidden")) return;
  m.classList.add("ixp-hidden");
  if(ixLastFocus&&document.contains(ixLastFocus)) ixLastFocus.focus();
  ixLastFocus=null;
}

/* ---------- apply / reset ---------- */

function applyInterior(id){
  const d=INTERIOR_DESIGNS.find(x=>x.id===id); if(!d) return;
  if(!currentResult){toast("Generate a house plan first, then apply a design.");return;}
  const matching=ixRoomsFor(d.space);
  if(!matching.length){toast(`Your plan has no ${ixLabel(d.space).toLowerCase()} to apply this to.`);return;}
  const modal=$("interiorModal");
  const boxes=(modal&&!modal.classList.contains("ixp-hidden"))?[...modal.querySelectorAll('input[name="ixRoom"]')]:[];
  const chosen=boxes.length?new Set(boxes.filter(b=>b.checked).map(b=>b.value)):null;
  const hits=chosen?matching.filter(r=>chosen.has(r.name||"")):matching;
  if(!hits.length){toast("Select at least one room to apply this design to.");return;}

  hits.forEach(r=>{ roomThemes[r.name]=d.palette; ixState.applied[r.name]=d.id; });
  applyThemesTo2D();
  let rebuilt=false;
  if(typeof threeScenes!=="undefined"&&typeof buildThreeHouse==="function"){
    [...threeScenes.keys()].forEach(m=>{ if(m.id){ buildThreeHouse(m.id); rebuilt=true; } });
  }
  closeInterior();
  renderInteriors();
  toast(`Applied "${d.title}" to ${hits.length} room${hits.length>1?"s":""}: ${hits.map(r=>r.name).join(", ")}.${rebuilt?" 3D view refreshed.":""}`);
}

function clearInteriorThemes(){
  Object.keys(roomThemes).forEach(k=>delete roomThemes[k]);
  ixState.applied={};
  if(currentResult){
    renderEditor();
    const v=$("resultVisual"); const active=document.querySelector(".view-tab.active");
    if(v&&active&&/2D/.test(active.textContent)) v.innerHTML=(typeof uniqueSvg==="function"?uniqueSvg(currentResult.data.floorplan_svg):currentResult.data.floorplan_svg)||"";
    attachRoomInteractions();
  }
  if(typeof threeScenes!=="undefined"&&typeof buildThreeHouse==="function"){
    [...threeScenes.keys()].forEach(m=>{ if(m.id) buildThreeHouse(m.id); });
  }
  renderInteriors();
  toast("Interior colours reset.");
}

/* Tints each themed room with a translucent overlay, so the floor texture, furniture and
   room geometry of the 2D plan stay exactly as generated. */
function applyThemesTo2D(){
  const rooms=ixPlanRooms();
  const NS="http://www.w3.org/2000/svg";
  document.querySelectorAll("#resultVisual, #editorSvg").forEach(stage=>{
    stage.querySelectorAll(".floorplan-room").forEach((el,i)=>{
      const rect=el.querySelector(".room-rectangle")||el.querySelector("rect"); if(!rect) return;
      const th=roomThemes[rooms[i]?.name];
      let tint=el.querySelector(".ix-tint");
      if(!th){ if(tint) tint.remove(); return; }
      if(!tint){
        tint=document.createElementNS(NS,"rect");
        tint.setAttribute("class","ix-tint");
        tint.setAttribute("pointer-events","none");
        ["x","y","width","height"].forEach(a=>tint.setAttribute(a,rect.getAttribute(a)));
        rect.insertAdjacentElement("afterend",tint);
      }
      tint.setAttribute("fill",th.floor);
      tint.setAttribute("fill-opacity","0.38");
    });
  });
}

/* one keyboard listener for the whole page: Escape closes, Tab stays inside the open dialog */
document.addEventListener("keydown",e=>{
  const m=$("interiorModal"); if(!m||m.classList.contains("ixp-hidden")) return;
  if(e.key==="Escape"){ closeInterior(); return; }
  if(e.key!=="Tab") return;
  const f=[...m.querySelectorAll('button:not([disabled]),input:not([disabled]),[href]')].filter(x=>x.offsetParent!==null);
  if(!f.length) return;
  const first=f[0],last=f[f.length-1];
  if(e.shiftKey&&document.activeElement===first){ e.preventDefault(); last.focus(); }
  else if(!e.shiftKey&&document.activeElement===last){ e.preventDefault(); first.focus(); }
});