/* ===== Dollhouse 3D viewer: cutaway walls, doors, windows, floors, furniture (Three.js r128+) ===== */
const threeScenes=new Map();
let activeThreeMount=null;
const roomThemes={};          // room name -> palette from Interior Ideas
const WALL_H=9, WALL_T=.4;

function floorTex(kind,w,h){
  const c=document.createElement("canvas");c.width=c.height=128;const g=c.getContext("2d");
  if(kind==="wood"){
    g.fillStyle="#d8b78c";g.fillRect(0,0,128,128);
    ["#cfa97b","#dcbd94","#d3b085","#e0c39c"].forEach((col,i)=>{g.fillStyle=col;g.fillRect(0,i*32,128,31);g.fillStyle="rgba(0,0,0,.2)";g.fillRect((i*47)%128,i*32,2,32);});
  }else if(kind==="tile"){
    g.fillStyle="#eef1f4";g.fillRect(0,0,128,128);g.strokeStyle="#c9d1da";g.lineWidth=3;g.strokeRect(0,0,128,128);
  }else{
    g.fillStyle="#b4b9c0";g.fillRect(0,0,128,128);g.fillStyle="rgba(0,0,0,.07)";
    for(let i=0;i<220;i++)g.fillRect((i*37)%128,(i*91)%128,2,2);
  }
  const t=new THREE.CanvasTexture(c);t.wrapS=t.wrapT=THREE.RepeatWrapping;
  const s=kind==="tile"?1.5:3;t.repeat.set(w/s,h/s);
  if(THREE.SRGBColorSpace)t.colorSpace=THREE.SRGBColorSpace;else t.encoding=THREE.sRGBEncoding;
  return t;
}

function createHouse(rooms){
  const mc={};
  const M=(c,o)=>{const k=c+JSON.stringify(o||{});return mc[k]||(mc[k]=new THREE.MeshStandardMaterial(Object.assign({color:c,roughness:.7,metalness:.03},o||{})));};
  const bx=(p,m,w,h,d,x,y,z)=>{const s=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),m);s.position.set(x,y,z);s.castShadow=true;s.receiveShadow=true;p.add(s);return s;};
  const fb=(p,c,w,h,d,x,y0,z,o)=>bx(p,M(c,o),w,h,d,x,y0+h/2,z);

  const root=new THREE.Group();
  const W={n:new THREE.Group(),s:new THREE.Group(),e:new THREE.Group(),w:new THREE.Group(),i:new THREE.Group()};
  Object.values(W).forEach(g=>root.add(g));

  const kind=n=>/park|garage/i.test(n)?"park":/bath|toilet/i.test(n)?"bath":/bed/i.test(n)?"bed":/living|hall/i.test(n)?"liv":/dining/i.test(n)?"din":/kitchen/i.test(n)?"kit":"oth";
  const K=rooms.map(r=>kind(r.name));
  const R=v=>Math.round(v*100)/100;
  const at=(x,y)=>rooms.findIndex(r=>x>r.x&&x<r.x+r.w&&y>r.y&&y<r.y+r.h);

  // ---- merge room edges into unique wall segments ----
  const lines={h:new Map(),v:new Map()};
  const addL=(ax,f,a,b)=>{if(!lines[ax].has(f))lines[ax].set(f,[]);lines[ax].get(f).push([a,b]);};
  rooms.forEach(r=>{const x0=R(r.x),x1=R(r.x+r.w),y0=R(r.y),y1=R(r.y+r.h);
    addL("h",y0,x0,x1);addL("h",y1,x0,x1);addL("v",x0,y0,y1);addL("v",x1,y0,y1);});
  const segs=[];
  ["h","v"].forEach(ax=>lines[ax].forEach((iv,f)=>{
    const pts=[...new Set(iv.flat())].sort((a,b)=>a-b);
    for(let k=0;k<pts.length-1;k++){
      const a=pts[k],b=pts[k+1],m=(a+b)/2;
      if(b-a<.05||!iv.some(([s,e])=>m>s&&m<e))continue;
      const A=ax==="h"?at(m,f-.15):at(f-.15,m), B=ax==="h"?at(m,f+.15):at(f+.15,m);
      segs.push({ax,f,a,b,A,B,int:A>=0&&B>=0});
    }
  }));

  // ---- doors between connected rooms (every room gets at least one) ----
  const pub=k=>k==="liv"||k==="din";
  const want=s=>{const a=K[s.A],b=K[s.B];if(a==="park"||b==="park")return a==="liv"||b==="liv";
    return pub(a)||pub(b)||(a==="bath"&&b==="bed")||(a==="bed"&&b==="bath");};
  const doors=rooms.map(()=>0);
  segs.forEach(s=>{if(s.int&&s.b-s.a>=3.4&&want(s)){s.door=1;doors[s.A]++;doors[s.B]++;}});
  rooms.forEach((r,i)=>{if(doors[i])return;
    const c=segs.filter(s=>s.int&&(s.A===i||s.B===i)&&s.b-s.a>=3.4).sort((p,q)=>(q.b-q.a)-(p.b-p.a))[0];
    if(c&&!c.door){c.door=1;doors[c.A]++;doors[c.B]++;}});

  // ---- build walls with openings ----
  const th0=Object.values(roomThemes)[0];
  const wm=M(th0?th0.wall:"#f4f5f7",{roughness:.85});
  const gm=M("#9fd3f5",{transparent:true,opacity:.35,roughness:.1,depthWrite:false});
  const piece=(g,s,from,to,y0,y1)=>{const L=to-from,h=y1-y0,c=(from+to)/2;if(L<.01||h<.01)return;
    if(s.ax==="h")bx(g,wm,L,h,WALL_T,c,y0+h/2,s.f);else bx(g,wm,WALL_T,h,L,s.f,y0+h/2,c);};
  let nDoor=0,nWin=0;
  segs.forEach(s=>{
    const ri=s.A>=0?s.A:s.B;
    if(!s.int&&K[ri]==="park")return;                      // open carport
    const g=s.int?W.i:W[s.ax==="h"?(s.A>=0?"s":"n"):(s.A>=0?"e":"w")];
    const a=s.a-WALL_T/2,b=s.b+WALL_T/2,len=s.b-s.a,mid=(s.a+s.b)/2;
    let op=null;
    if(s.door){op={w:3.2,y0:0,y1:7};nDoor++;}
    else if(!s.int&&len>=3&&K[ri]!=="oth"){op={w:Math.min(len*.6,K[ri]==="bath"?2:4.5),y0:3,y1:7,glass:1};nWin++;}
    if(!op){piece(g,s,a,b,0,WALL_H);return;}
    const f=mid-op.w/2,t=mid+op.w/2;
    piece(g,s,a,f,0,WALL_H);piece(g,s,t,b,0,WALL_H);piece(g,s,f,t,op.y1,WALL_H);if(op.y0)piece(g,s,f,t,0,op.y0);
    if(op.glass){const gh=op.y1-op.y0,gy=(op.y0+op.y1)/2;
      if(s.ax==="h"){bx(g,gm,op.w,gh,.06,mid,gy,s.f);bx(g,M("#3f4650"),op.w+.2,.15,WALL_T+.1,mid,op.y0,s.f);bx(g,M("#3f4650"),op.w+.2,.15,WALL_T+.1,mid,op.y1,s.f);}
      else{bx(g,gm,.06,gh,op.w,s.f,gy,mid);bx(g,M("#3f4650"),WALL_T+.1,.15,op.w+.2,s.f,op.y0,mid);bx(g,M("#3f4650"),WALL_T+.1,.15,op.w+.2,s.f,op.y1,mid);}}
    if(s.door){const hz=s.ax==="h"?[f-.05,s.f]:[s.f,f-.05];bx(W.i,M("#6b4a32"),s.ax==="h"?3.3:.18,.2,s.ax==="h"?.18:3.3,mid,7.1,s.f);
      if(s.ax==="v"){W.i.children[W.i.children.length-1].position.set(s.f,7.1,mid);}}
  });

  // ---- floors ----
  const floors=[];
  rooms.forEach((r,i)=>{
    const k=K[i],kd=(k==="bed"||k==="liv"||k==="din")?"wood":(k==="kit"||k==="bath")?"tile":"conc";
    const th=roomThemes[r.name];
    const mat=new THREE.MeshStandardMaterial({map:floorTex(kd,r.w,r.h),color:th?new THREE.Color(th.floor).lerp(new THREE.Color(0xffffff),.45):0xffffff,roughness:.55});
    const f=bx(root,mat,r.w,.4,r.h,r.x+r.w/2,-.2,r.y+r.h/2);f.castShadow=false;f.userData.i=i;floors.push(f);
  });

  // ---- furniture ----
  const bed=(g,w,h,fc,ac)=>{const z=-h/2+3.6;
    fb(g,fc,5.6,1,6.6,0,0,z);fb(g,"#f7f5f2",5.2,.8,6.2,0,1,z+.1);fb(g,ac,5.25,.25,3.6,0,1.7,z+1.4);
    fb(g,fc,6,3.4,.4,0,0,-h/2+.4);[-1.2,1.2].forEach(x=>fb(g,"#ffffff",2,.45,1.2,x,1.75,-h/2+1.3));
    [-1,1].forEach(s=>fb(g,fc,1.4,1.6,1.4,s*3.9,0,-h/2+1));
    if(w>=10)fb(g,"#c2a584",2.1,7,5,-w/2+1.2,0,-h/2+3.8);};
  const liv=(g,w,h,fc,ac)=>{const x=-w*.06,z=-h/2;
    fb(g,"#d9d2c7",Math.min(8,w-3),.04,5.5,x,0,z+3.9);
    fb(g,fc,7,1.2,2.8,x,0,z+1.8);fb(g,fc,7,2.6,.8,x,0,z+.65);[-3.2,3.2].forEach(s=>fb(g,fc,.7,2,2.8,x+s,0,z+1.8));
    [-1.7,0,1.7].forEach(s=>fb(g,ac,1.5,1.1,.5,x+s,1.2,z+1));
    fb(g,"#6b5642",3.4,1.1,1.8,x,0,z+5.2);
    fb(g,"#6b5642",1.2,2,5,-w/2+.9,0,0);fb(g,"#1f2937",.2,2.2,4,-w/2+.45,2.6,0);
    fb(g,"#7c5a43",1,1,1,w/2-1,0,z+1);fb(g,"#4f8d57",1.6,2.4,1.6,w/2-1,1,z+1);};
  const din=(g,w,h,fc)=>{fb(g,fc,5.5,.2,3,0,2.4,0);
    [[-2.5,-1.3],[2.5,-1.3],[-2.5,1.3],[2.5,1.3]].forEach(([x,z])=>fb(g,"#4b3a2c",.25,2.4,.25,x,0,z));
    [[-1.4,-2.3],[1.4,-2.3],[-1.4,2.3],[1.4,2.3]].forEach(([x,z])=>{
      fb(g,"#b08968",1.3,.18,1.3,x,1.5,z);fb(g,"#b08968",1.3,1.6,.18,x,1.6,z+(z<0?-.6:.6));
      [[-.5,-.5],[.5,-.5],[-.5,.5],[.5,.5]].forEach(([a,b])=>fb(g,"#4b3a2c",.15,1.5,.15,x+a,0,z+b));});
    fb(g,"#fbbf24",1.6,.5,1.6,0,6.3,0,{emissive:"#f59e0b",emissiveIntensity:.5});};
  const kit=(g,w,h,fc)=>{const d=Math.min(2.1,h*.55),z=-h/2+d/2,l=w-3.4,x=1.5;
    fb(g,fc,l,2.9,d,x,0,z);fb(g,"#394150",l+.05,.2,d+.15,x,2.9,z);fb(g,fc,l,2.2,1.1,x,5,-h/2+.55);
    fb(g,"#e5e7eb",2.7,6.3,2.6,-w/2+1.5,0,-h/2+1.4);
    fb(g,"#111827",2.2,.08,Math.min(1.6,d-.3),x+l*.2,3.1,z);fb(g,"#9aa5b1",2.2,.08,Math.min(1.4,d-.4),x-l*.2,3.1,z);};
  const bath=(g,w,h)=>{
    fb(g,"#ffffff",1.3,1.1,1.8,-w/2+1.2,0,-h/2+1.2);fb(g,"#ffffff",1.4,1.8,.7,-w/2+1.2,0,-h/2+.45);
    fb(g,"#c9b79c",2.2,2.7,1.5,-.2,0,-h/2+.8);fb(g,"#ffffff",2,.2,1.3,-.2,2.7,-h/2+.8);fb(g,"#bfe3f5",1.8,2.4,.06,-.2,4,-h/2+.05);
    if(w>=6.5){fb(g,"#e5e7eb",2.4,.2,2.4,w/2-1.4,0,h/2-1.4);fb(g,"#aee0f7",.06,6,2.4,w/2-2.6,.2,h/2-1.4,{transparent:true,opacity:.3});}};
  const park=(g,w,h)=>{const L=Math.min(h-2,12),Wd=Math.min(w-3,5.6);
    fb(g,"#475569",Wd,1.5,L,0,1,0);fb(g,"#475569",Wd*.88,1.4,L*.5,0,2.5,-L*.05);
    fb(g,"#9bd5ff",Wd*.9,1.1,L*.45,0,2.6,-L*.05,{transparent:true,opacity:.7});
    [[-1,-1],[1,-1],[-1,1],[1,1]].forEach(([a,b])=>{const c=new THREE.Mesh(new THREE.CylinderGeometry(1,1,.8,16),M("#111827"));
      c.rotation.z=Math.PI/2;c.position.set(a*Wd/2,1,b*L*.32);c.castShadow=true;g.add(c);});};
  const F=new THREE.Group();root.add(F);
  rooms.forEach((r,i)=>{
    const g=new THREE.Group();g.position.set(r.x+r.w/2,0,r.y+r.h/2);F.add(g);
    const th=roomThemes[r.name],fc=th?th.furniture:null,ac=th?th.accent:null;
    if(K[i]==="bed")bed(g,r.w,r.h,fc||"#8a6a4b",ac||"#7aa2c9");
    else if(K[i]==="liv")liv(g,r.w,r.h,fc||"#8f9bb3",ac||"#e0a33b");
    else if(K[i]==="din")din(g,r.w,r.h,fc||"#9a7552");
    else if(K[i]==="kit")kit(g,r.w,r.h,fc||"#d8d0c0");
    else if(K[i]==="bath")bath(g,r.w,r.h);
    else if(K[i]==="park")park(g,r.w,r.h);
  });

  // ---- room labels ----
  const LB=new THREE.Group();root.add(LB);
  rooms.forEach(r=>{
    const c=document.createElement("canvas");c.width=512;c.height=160;const g=c.getContext("2d");
    g.fillStyle="rgba(255,255,255,.88)";g.fillRect(0,0,512,160);
    g.fillStyle="#15213b";g.textAlign="center";g.font="bold 54px Arial";g.fillText(r.name,256,72);
    g.fillStyle="#64748b";g.font="40px Arial";g.fillText(Math.round(r.w*r.h)+" sq ft",256,126);
    const tx=new THREE.CanvasTexture(c);if(THREE.SRGBColorSpace)tx.colorSpace=THREE.SRGBColorSpace;else tx.encoding=THREE.sRGBEncoding;
    const sp=new THREE.Sprite(new THREE.SpriteMaterial({map:tx,transparent:true,depthTest:false}));
    const sw=Math.min(5.4,r.w*.8);sp.scale.set(sw,sw*160/512,1);sp.position.set(r.x+r.w/2,1.5,r.y+r.h/2);sp.renderOrder=10;LB.add(sp);
  });
  return {root,W,F,LB,floors,stats:{segments:segs.length,doors:nDoor,windows:nWin}};
}

function disposeThreeInstance(mount){
  const inst=threeScenes.get(mount);
  if(!inst)return;
  cancelAnimationFrame(inst.frame);
  if(inst.onResize)window.removeEventListener("resize",inst.onResize);
  inst.scene.traverse(o=>{
    if(o.geometry)o.geometry.dispose();
    [].concat(o.material||[]).forEach(m=>{if(m.map)m.map.dispose();m.dispose();});
  });
  inst.renderer.dispose();
  if(inst.renderer.domElement?.parentNode)inst.renderer.domElement.parentNode.removeChild(inst.renderer.domElement);
  threeScenes.delete(mount);
  if(activeThreeMount===mount)activeThreeMount=null;
}

function threeMissingMessage(mount){
  mount.innerHTML=`<div class="empty-state"><h3>3D library could not be loaded</h3><p>Put <b>three.min.js</b> inside <b>frontend/libs/</b> and reload with Ctrl+Shift+R.</p></div>`;
}

function buildThreeHouse(mountId){
  const mount=$(mountId);if(!mount)return;
  disposeThreeInstance(mount);
  if(typeof THREE==="undefined"){threeMissingMessage(mount);return;}
  const rooms=roomGeometry();
  if(!rooms.length){mount.innerHTML=`<div class="empty-state"><h3>Generate a plan first</h3><p>The 3D model is created from the returned room geometry.</p></div>`;return;}

  mount.innerHTML=`<div class="house-3d" id="${mountId}-house">
    <div class="three-hud"><strong>Interactive 3D Concept</strong><span>Drag to rotate • Wheel to zoom • Shift+drag to pan • Click a room</span></div>
    <div class="three-toolbar">
      <div class="seg" data-g="wall"><button data-v="cut" class="on">Cutaway</button><button data-v="full">Full walls</button><button data-v="open">Open</button></div>
      <div class="seg" data-g="view"><button data-v="iso" class="on">3D</button><button data-v="top">Top</button><button data-v="front">Front</button></div>
      <div class="seg"><button data-t="lab" class="on">Labels</button><button data-t="fur" class="on">Furniture</button></div>
    </div></div>`;
  const host=$(`${mountId}-house`);
  const canvas=document.createElement("canvas");canvas.className="three-canvas";host.appendChild(canvas);
  const width=Math.max(host.clientWidth,700),height=Math.max(host.clientHeight,520);
  const modern=!!THREE.SRGBColorSpace;

  const scene=new THREE.Scene();scene.background=new THREE.Color(0xeef2f7);
  const camera=new THREE.PerspectiveCamera(40,width/height,.1,2000);
  let renderer;
  try{renderer=new THREE.WebGLRenderer({canvas,antialias:true});}
  catch(e){mount.innerHTML=`<div class="empty-state"><h3>WebGL is not available</h3><p>Your browser blocked WebGL, so the 3D view cannot be drawn.</p></div>`;return;}
  renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,2));
  renderer.setSize(width,height,false);
  if(modern)renderer.outputColorSpace=THREE.SRGBColorSpace;else renderer.outputEncoding=THREE.sRGBEncoding;
  renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFSoftShadowMap;

  const H=createHouse(rooms);scene.add(H.root);
  const box=new THREE.Box3().setFromObject(H.root);
  const size=box.getSize(new THREE.Vector3()),cb=box.getCenter(new THREE.Vector3());
  const maxSize=Math.max(size.x,size.z,20);
  const center=new THREE.Vector3(cb.x,2,cb.z);

  scene.add(new THREE.HemisphereLight(0xffffff,0xaab4c4,modern?0.9:0.8));
  const sun=new THREE.DirectionalLight(0xffffff,modern?1.3:0.7);
  sun.position.set(center.x+maxSize*.6,maxSize*1.1,center.z+maxSize*.5);sun.target.position.copy(center);
  sun.castShadow=true;sun.shadow.mapSize.set(2048,2048);sun.shadow.bias=-.0004;
  const sc=sun.shadow.camera;sc.left=-maxSize;sc.right=maxSize;sc.top=maxSize;sc.bottom=-maxSize;sc.near=1;sc.far=maxSize*4;
  scene.add(sun);scene.add(sun.target);
  const fill=new THREE.DirectionalLight(0xcfe6ff,modern?.35:.3);fill.position.set(center.x-maxSize,maxSize*.6,center.z-maxSize*.6);scene.add(fill);

  const ground=new THREE.Mesh(new THREE.PlaneGeometry(400,400),new THREE.MeshStandardMaterial({color:0xe9eef4,roughness:1}));
  ground.rotation.x=-Math.PI/2;ground.position.y=-.5;ground.receiveShadow=true;scene.add(ground);
  const grid=new THREE.GridHelper(400,100,0xd5dce5,0xe0e6ed);grid.position.y=-.49;scene.add(grid);

  const spherical={theta:-.78,phi:.95,radius:maxSize*1.55};
  function updateCamera(){
    const s=spherical;
    camera.position.set(center.x+s.radius*Math.sin(s.phi)*Math.sin(s.theta),center.y+s.radius*Math.cos(s.phi),center.z+s.radius*Math.sin(s.phi)*Math.cos(s.theta));
    camera.lookAt(center);camera.near=Math.max(.1,maxSize/1000);camera.far=Math.max(600,maxSize*12);camera.updateProjectionMatrix();
  }
  updateCamera();

  let dragging=false,pan=false,lx=0,ly=0,sx=0,sy=0;
  canvas.addEventListener("contextmenu",e=>e.preventDefault());
  canvas.addEventListener("pointerdown",e=>{dragging=true;pan=e.shiftKey||e.button===2;lx=sx=e.clientX;ly=sy=e.clientY;canvas.setPointerCapture(e.pointerId);});
  canvas.addEventListener("pointermove",e=>{
    if(!dragging)return;const dx=e.clientX-lx,dy=e.clientY-ly;lx=e.clientX;ly=e.clientY;
    if(pan){const k=spherical.radius*.0016,t=spherical.theta;
      center.x-=Math.cos(t)*dx*k;center.z+=Math.sin(t)*dx*k;center.x-=Math.sin(t)*dy*k;center.z-=Math.cos(t)*dy*k;}
    else{spherical.theta-=dx*.012;spherical.phi=Math.max(.12,Math.min(1.5,spherical.phi-dy*.01));}
    updateCamera();
  });
  const ray=new THREE.Raycaster(),v2=new THREE.Vector2();
  canvas.addEventListener("pointerup",e=>{
    dragging=false;if(Math.hypot(e.clientX-sx,e.clientY-sy)>5)return;
    const r=canvas.getBoundingClientRect();v2.set((e.clientX-r.left)/r.width*2-1,-(e.clientY-r.top)/r.height*2+1);
    ray.setFromCamera(v2,camera);const hit=ray.intersectObjects(H.floors)[0];if(!hit)return;
    const i=hit.object.userData.i;
    H.floors.forEach((f,j)=>{f.material.emissive.setHex(j===i?0x1d4ed8:0);f.material.emissiveIntensity=.25;});
    if(typeof selectRoom==="function")selectRoom(i);
  });
  canvas.addEventListener("pointercancel",()=>{dragging=false;});
  canvas.addEventListener("wheel",e=>{e.preventDefault();spherical.radius=Math.max(maxSize*.5,Math.min(maxSize*4,spherical.radius*(e.deltaY>0?1.08:.92)));updateCamera();},{passive:false});

  const onResize=()=>{if(!host.isConnected)return;const w=Math.max(host.clientWidth,300),h=Math.max(host.clientHeight,520);camera.aspect=w/h;camera.updateProjectionMatrix();renderer.setSize(w,h,false);};
  window.addEventListener("resize",onResize);

  const inst={scene,camera,renderer,center,spherical,maxSize,updateCamera,onResize,frame:0,mode:"cut",H};
  threeScenes.set(mount,inst);activeThreeMount=mount;

  host.querySelector(".three-toolbar").addEventListener("click",e=>{
    const b=e.target.closest("button");if(!b)return;const grp=b.parentElement.dataset.g;
    if(b.dataset.t){b.classList.toggle("on");(b.dataset.t==="lab"?H.LB:H.F).visible=b.classList.contains("on");return;}
    if(grp==="wall")inst.mode=b.dataset.v;else if(grp==="view")set3DMode(b.dataset.v);
    [...b.parentElement.children].forEach(x=>x.classList.toggle("on",x===b));
  });

  const dirs={n:[0,-1],s:[0,1],e:[1,0],w:[-1,0]};
  const animate=()=>{
    if(!threeScenes.has(mount))return;
    inst.frame=requestAnimationFrame(animate);
    const s=spherical;
    ["n","s","e","w","i"].forEach(k=>{
      let t=1;
      if(inst.mode==="open")t=.18;
      else if(inst.mode==="cut"){
        if(k==="i")t=.55;
        else{const d=dirs[k];if(s.phi<.5||(d[0]*Math.sin(s.theta)+d[1]*Math.cos(s.theta))*Math.sin(s.phi)>.15)t=.12;}
      }
      const g=H.W[k];g.scale.y+=(t-g.scale.y)*.2;
    });
    renderer.render(scene,camera);
  };
  animate();
}

function build3DInto(mountId){buildThreeHouse(mountId);}

function render3D(){
  if(!currentResult){$("threeEmpty").classList.remove("hidden");$("house3d").classList.add("hidden");return;}
  $("threeEmpty").classList.add("hidden");$("house3d").classList.remove("hidden");
  requestAnimationFrame(()=>buildThreeHouse("house3d"));
}

function currentThreeInstance(){
  return (activeThreeMount&&threeScenes.get(activeThreeMount))||threeScenes.get($("house3d"));
}
function applyCameraAngles(theta,phi,f){
  const inst=currentThreeInstance();if(!inst)return;
  inst.spherical.theta=theta;inst.spherical.phi=phi;inst.spherical.radius=inst.maxSize*f;inst.updateCamera();
}
function reset3DView(){applyCameraAngles(-.78,.95,1.55);const s=$("viewAngle");if(s)s.value="iso";}
function set3DMode(mode){
  if(mode==="top")applyCameraAngles(0,.12,1.5);
  else if(mode==="front")applyCameraAngles(0,1.3,1.5);
  else applyCameraAngles(-.78,.95,1.55);
  const s=$("viewAngle");if(s)s.value=mode;
}