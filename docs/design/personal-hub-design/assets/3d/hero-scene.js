import * as T from 'three';
const C={ink:0x1b1f4b,teal:0x14b3a0,tealD:0x0b7f7a,saf:0xffc02a,coral:0xf2503b,cream:0xfff6e2,skin:0xf0b088,hair:0x1b1f4b,indigo:0x5a5ff0,white:0xffffff};
const gm=new T.DataTexture(new Uint8Array([120,120,120,255,205,205,205,255,255,255,255,255]),3,1);gm.magFilter=gm.minFilter=T.NearestFilter;gm.needsUpdate=true;
const mats={};const mat=(c,s)=>mats[c+'_'+s]||(mats[c+'_'+s]=new T.MeshToonMaterial({color:c,gradientMap:gm,side:s||T.FrontSide}));
const inkM=(w)=>{const m=new T.MeshBasicMaterial({color:C.ink,side:T.BackSide});m.onBeforeCompile=s=>{s.vertexShader=s.vertexShader.replace('#include <begin_vertex>','vec3 transformed=position+normalize(normal)*'+w.toFixed(4)+';')};m.customProgramCacheKey=()=>'ink'+w;return m};
const inks={};const ink=w=>inks[w]||(inks[w]=inkM(w));
function mesh(g,c,p,w=.028){const m=new T.Mesh(g,mat(c));if(w)m.add(new T.Mesh(g,ink(w)));if(p)p.add(m);return m}
const V=(x,y,z)=>new T.Vector3(x,y,z);
function cap(a,b,ra,rb,c,p,w,bulge=0){const L=a.distanceTo(b),pts=[],n=10;
 for(let i=0;i<=n;i++){const t=-Math.PI/2+i/n*Math.PI/2;pts.push(new T.Vector2(Math.max(1e-4,ra*Math.cos(t)),ra*Math.sin(t)))}
 for(let i=1;i<12;i++){const u=i/12;pts.push(new T.Vector2(ra+(rb-ra)*u+bulge*Math.sin(Math.PI*u),L*u))}
 for(let i=0;i<=n;i++){const t=i/n*Math.PI/2;pts.push(new T.Vector2(Math.max(1e-4,rb*Math.cos(t)),L+rb*Math.sin(t)))}
 const m=mesh(new T.LatheGeometry(pts,28),c,p,w);m.position.copy(a);m.quaternion.setFromUnitVectors(V(0,1,0),b.clone().sub(a).normalize());return m}
function sph(r,c,p,pos,s,w){const m=mesh(new T.SphereGeometry(r,36,26),c,p,w);m.position.set(...pos);if(s)m.scale.set(...s);return m}
function rbox(w,h,d,r,c,p,pos,ol,nm){const s=new T.Shape(),x=-w/2,y=-h/2;s.moveTo(x+r,y);s.lineTo(x+w-r,y);s.quadraticCurveTo(x+w,y,x+w,y+r);s.lineTo(x+w,y+h-r);s.quadraticCurveTo(x+w,y+h,x+w-r,y+h);s.lineTo(x+r,y+h);s.quadraticCurveTo(x,y+h,x,y+h-r);s.lineTo(x,y+r);s.quadraticCurveTo(x,y,x+r,y);
 const bv=Math.min(.05,d/3);const g=new T.ExtrudeGeometry(s,{depth:d-2*bv,bevelSize:bv,bevelThickness:bv,bevelSegments:3,curveSegments:8});g.translate(0,0,-(d-2*bv)/2);
 const m=new T.Mesh(g,mat(c));const o=ol===undefined?.035:ol;if(o){const s2=new T.Mesh(g,new T.MeshBasicMaterial({color:C.ink,side:T.BackSide}));s2.scale.set(1+2*o/(w+.1),1+2*o/(h+.1),1+2*o/d);m.add(s2)}m.position.set(...(pos||[0,0,0]));p&&p.add(m);return m}
function lights(s){s.add(new T.AmbientLight(0xffffff,1.1));const d=new T.DirectionalLight(0xffffff,2.4);d.position.set(3,5,6);s.add(d)}
function hero(){
 const g=new T.Group();
 // torso
 const P=[[.02,-.62],[.36,-.6],[.45,-.42],[.4,-.12],[.43,.1],[.58,.42],[.68,.72],[.62,.95],[.4,1.1],[.2,1.16],[.02,1.18]].map(a=>new T.Vector2(...a));
 const cv=new T.SplineCurve(P).getPoints(60).map(p=>new T.Vector2(Math.max(p.x,1e-4),p.y));
 const t=mesh(new T.LatheGeometry(cv,44),C.teal,g);t.scale.set(1.08,1,.72);
 const belt=mesh(new T.CylinderGeometry(.46,.475,.15,40),C.saf,g);belt.position.y=-.3;belt.scale.set(1.08,1,.8);
 const bk=mesh(new T.CylinderGeometry(.13,.13,.08,6),C.cream,g,.022);bk.rotation.x=Math.PI/2;bk.position.set(0,-.3,.4);
 // emblem: node hub
 const em=new T.Group();em.position.set(0,.62,.475);em.rotation.x=-.1;g.add(em);
 const d=mesh(new T.CylinderGeometry(.27,.27,.07,6),C.saf,em,.024);d.rotation.x=Math.PI/2;
 const nk=(x,y,r)=>{const m=new T.Mesh(new T.CylinderGeometry(r,r,.06,20),new T.MeshBasicMaterial({color:C.ink}));m.rotation.x=Math.PI/2;m.position.set(x,y,.03);em.add(m)};
 nk(0,0,.07);for(let i=0;i<3;i++){const a=Math.PI/2+i*2.0944,x=Math.cos(a)*.165,y=Math.sin(a)*.165;nk(x,y,.045);const l=new T.Mesh(new T.BoxGeometry(.165,.032,.05),new T.MeshBasicMaterial({color:C.ink}));l.position.set(x/2,y/2,.03);l.rotation.z=a;em.add(l)}
 // neck + head
 cap(V(0,1.05,0),V(0,1.35,.02),.19,.17,C.skin,g,.02);
 const h=new T.Group();h.position.set(0,1.72,.05);h.rotation.set(-.12,0,0);g.add(h);
 sph(.42,C.skin,h,[0,0,0],[.92,1.08,.95]);
 sph(.1,C.skin,h,[-.39,-.03,-.02],[.6,1,.8],.02);sph(.1,C.skin,h,[.39,-.03,-.02],[.6,1,.8],.02);
 // mask band
 const mk=mesh(new T.SphereGeometry(.45,48,14,Math.PI*1.04,Math.PI*.92,Math.PI*.385,Math.PI*.165),C.ink,h,0);mk.rotation.y=Math.PI;mk.material=new T.MeshToonMaterial({color:C.tealD,gradientMap:gm,side:T.DoubleSide});mk.scale.set(.93,1.08,.97);
 const eye=(s)=>{const e=new T.Mesh(new T.SphereGeometry(.1,24,16),new T.MeshBasicMaterial({color:C.white}));e.scale.set(1.05,.62,.3);e.position.set(s*.16,.055,.4);e.rotation.set(0,s*.36,s*.3);const o=new T.Mesh(e.geometry,new T.MeshBasicMaterial({color:C.ink}));o.scale.set(1.28,1.4,.8);o.position.z=-.02;e.add(o);h.add(e)};eye(-1);eye(1);
 sph(.055,C.skin,h,[0,-.06,.43],[1,.9,.9],.014);
 const sm=new T.Mesh(new T.TorusGeometry(.13,.018,8,24,Math.PI*.75),new T.MeshBasicMaterial({color:C.ink}));sm.position.set(.02,-.13,.365);sm.rotation.set(.25,.05,Math.PI*1.1);h.add(sm);
 // hair
 const hr=mesh(new T.SphereGeometry(.45,40,20,0,Math.PI*2,0,Math.PI*.42),C.hair,h,0);hr.scale.set(.98,1.13,1);hr.rotation.x=-.42;hr.material=new T.MeshToonMaterial({color:0x2c3170,gradientMap:gm,side:T.DoubleSide});
 sph(.43,0x2c3170,h,[0,.06,-.09],[.98,1.02,.9],.0);
 [[-.2,.42,.22,-.9],[-.02,.47,.27,-.6],[.17,.44,.24,-.3],[.05,.52,.02,-.5],[-.15,.5,-.05,-.8]].forEach(a=>{const m=mesh(new T.ConeGeometry(.15,.42,16),0x2c3170,h,.02);m.position.set(a[0],a[1],a[2]);m.rotation.set(.35,0,a[3])});
 // arms. right arm (screen left) punches up-forward, other on hip
 const arm=(s,e,w,col)=>{sph(.25,C.teal,g,s.toArray());cap(s,e,.2,.165,C.teal,g,.028,.03);cap(e,w,.17,.13,C.teal,g,.028,.03);
  const dir=w.clone().sub(e).normalize();const c0=e.clone().lerp(w,.5);cap(c0,w.clone().add(dir.clone().multiplyScalar(.02)),.2,.165,C.cream,g,.028);
  const f=new T.Group();f.position.copy(w).add(dir.clone().multiplyScalar(.2));f.quaternion.setFromUnitVectors(V(0,1,0),dir);g.add(f);
  sph(.215,C.cream,f,[0,0,0],[1,1.02,.92]);for(let i=0;i<4;i++)sph(.07,C.cream,f,[-.135+i*.09,.16,.1],[.75,1,1.1],.014);sph(.075,C.cream,f,[.13,-.0,.18],[1.6,.8,.9],.014)};
 arm(V(-.68,.88,0),V(-1.12,1.42,.28),V(-1.42,2.12,.72));
 arm(V(.68,.88,0),V(1.18,.42,-.05),V(.74,-.02,.3));
 // legs
 const leg=(a,k,f,toe)=>{cap(a,k,.26,.19,C.teal,g,.028,.03);cap(k,f,.19,.13,C.teal,g,.028,.04);const c0=k.clone().lerp(f,.38);cap(c0,f,.225,.17,C.cream,g,.028);
  const dir=f.clone().sub(k).normalize();const ct=mesh(new T.TorusGeometry(.215,.05,12,30),C.saf,g,.02);ct.position.copy(c0);ct.quaternion.setFromUnitVectors(V(0,0,1),dir);
  cap(f,f.clone().add(toe),.17,.13,C.cream,g,.028)};
 leg(V(-.23,-.55,0),V(-.36,-1.45,.12),V(-.42,-2.35,-.2),V(-.03,-.27,.12));
 leg(V(.23,-.55,0),V(.52,-1.15,.55),V(.5,-1.85,-.08),V(.0,-.25,.06));
 // cape
 const W=22,H=30,cg=new T.PlaneGeometry(1,1,W,H);const cm=new T.Mesh(cg,new T.MeshToonMaterial({color:C.saf,gradientMap:gm,side:T.DoubleSide}));
 const e1=new T.Mesh(cg,inkM(.03)),e2=new T.Mesh(cg,(()=>{const m=inkM(-.03);m.side=T.FrontSide;return m})());
 const edge=new T.Mesh(new T.BufferGeometry(),new T.MeshBasicMaterial({color:C.ink}));g.add(cm,edge);
 const nE=(W+1)+(H)*2;
 const wave=(tm)=>{const p=cg.attributes.position;let k=0;for(let j=0;j<=H;j++){const v=j/H;for(let i=0;i<=W;i++){const u=i/W-.5;
   const wd=1.15+v*2.1,sw=v*v;const an=v*1.05,ca=Math.cos(an),sa=Math.sin(an);const x=u*wd*ca+sw*2.0+Math.sin(tm*1.6+v*5)*.1*v;const y=1.12+u*wd*sa-v*2.3+sw*1.25+Math.cos(u*3.14)*.06*(1-v)+Math.sin(tm*2+u*4+v*3)*.05*v;
   const z=-.3-v*1.2-Math.sin(u*13+v*2.6+tm*2.2)*.13*v-Math.sin(v*7-tm*3)*.1*v+Math.abs(u)*.45*(1-v);p.setXYZ(k++,x,y,z)}}p.needsUpdate=true;cg.computeVertexNormals();
   const pt=[];const at=(i,j)=>V().fromBufferAttribute(p,j*(W+1)+i);for(let j=0;j<=H;j+=3)pt.push(at(0,j));for(let i=2;i<=W;i+=2)pt.push(at(i,H));for(let j=H-3;j>=0;j-=3)pt.push(at(W,j));
   edge.geometry.dispose();edge.geometry=new T.TubeGeometry(new T.CatmullRomCurve3(pt,false,'centripetal'),110,.026,6)};
 wave(0);
 sph(.1,C.saf,g,[-.42,1.02,.32],null,.02);sph(.1,C.saf,g,[.42,1.02,.32],null,.02);
 return {g,h,wave};
}
function rend(cv,w,h,dpr){const r=new T.WebGLRenderer({canvas:cv,alpha:true,antialias:true,preserveDrawingBuffer:true});r.setPixelRatio(dpr);r.setSize(w,h,false);return r}
const POSE={rx:.12,ry:.3,rz:-.3};
export function mount(cv,o={}){
 let r;try{r=rend(cv,2,2,1)}catch(e){return null}
 const s=new T.Scene();lights(s);const H=hero();const piv=new T.Group();piv.add(H.g);H.g.position.y=.1;s.add(piv);
 const cam=new T.PerspectiveCamera(30,1,.1,50);cam.position.set(.25,.2,12.2);
 let tx=0,ty=0,cx=0,cy=0,raf=0,t0=performance.now();
 const size=()=>{const w=cv.clientWidth||600,h=cv.clientHeight||700;r.setPixelRatio(Math.min(2,devicePixelRatio||1));r.setSize(w,h,false);cam.aspect=w/h;cam.updateProjectionMatrix()};
 const draw=(t)=>{cx+=(tx-cx)*.07;cy+=(ty-cy)*.07;piv.rotation.set(POSE.rx+cy*.25,POSE.ry+cx*.7,POSE.rz-cx*.08);piv.position.set(0,Math.sin(t*1.3)*.09,0);H.h.rotation.y=-.2+cx*.4;H.wave(t);r.render(s,cam)};
 size();draw(0);
 if(o.still)return {canvas:cv};
 const mq=matchMedia('(prefers-reduced-motion: reduce)');
 const loop=()=>{raf=requestAnimationFrame(loop);if(document.hidden)return;draw((performance.now()-t0)/1000)};
 const sync=()=>{cancelAnimationFrame(raf);if(mq.matches)draw(0);else loop()};
 const mv=e=>{if(mq.matches)return;tx=(e.clientX/innerWidth-.5)*2;ty=(e.clientY/innerHeight-.5)*2};
 addEventListener('pointermove',mv);mq.addEventListener('change',sync);
 const ro=new ResizeObserver(()=>{size();draw(mq.matches?0:(performance.now()-t0)/1000)});ro.observe(cv);sync();
 return {stop(){cancelAnimationFrame(raf);ro.disconnect();removeEventListener('pointermove',mv);mq.removeEventListener('change',sync);r.dispose()}};
}
/* --- still objects, only for pre-rendered pictures --- */
export function still(cv,name,W,H,dpr=2){const r=rend(cv,W,H,dpr),s=new T.Scene();lights(s);const g=new T.Group();s.add(g);const cam=new T.PerspectiveCamera(26,W/H,.1,50);cam.position.set(0,0,10);
 const cyl=(a,b,h,c,p,pos,rot,w=.035,seg=40)=>{const m=mesh(new T.CylinderGeometry(a,b,h,seg),c,p,w);m.position.set(...pos);rot&&m.rotation.set(...rot);return m};
 if(name==='bust'){const h=hero();h.wave(1);g.add(h.g);h.g.position.y=-1.25;g.rotation.set(.02,-.42,.02);h.h.rotation.y=.25;cam.position.z=8.2}
 if(name==='learning'){ // open book + cards
  for(const sd of[-1,1]){const b=new T.Group();b.position.set(0,-.75,0);b.rotation.set(-.95,0,0);g.add(b);const c=new T.Group();c.rotation.y=sd*-.22;b.add(c);rbox(1.75,2.2,.12,.08,C.teal,c,[sd*.9,0,-.1]);rbox(1.6,2.02,.22,.05,C.cream,c,[sd*.86,0,.07],.02);
   for(let i=0;i<5;i++){rbox(i%3==2?.75:1.15,.09,.03,.03,i==0?C.coral:C.ink,c,[sd*.86-(i%3==2?.2:0),.7-i*.33,.2],0)}}
  const k=(x,y,z,c,rz)=>{const q=new T.Group();q.position.set(x,y,z);q.rotation.set(-.1,x*.12,rz);g.add(q);rbox(1.02,.74,.09,.1,c,q);rbox(.6,.09,.04,.04,C.ink,q,[-.1,.14,.06],0);rbox(.36,.09,.04,.04,C.ink,q,[-.22,-.1,.06],0)};
  k(-1.15,1.0,.2,C.saf,.18);k(.05,1.5,0,C.white,-.05);k(1.2,.95,.2,C.coral,-.2);g.rotation.y=-.2;g.position.y=-.15}
 const link=(a,b,r,c,w)=>cap(V(...a),V(...b),r,r,c,g,w);
 if(name==='antenna'){for(const x of[-1,1])for(const z of[-1,1])link([x*.62,-1.9,z*.5],[x*.08,1.1,z*.07],.055,C.ink,0);for(let i=0;i<4;i++){const u=i/4,q=.62-.54*u,y=-1.9+3*u,q2=.62-.54*(u+.25),y2=y+.75;for(const z of[-1,1]){link([-q,y,z*.45*(1-u)+z*.05],[q2,y2,z*.42*(1-u-.2)],.035,C.ink,0);link([-q2,y2,.05],[q2,y2,.05],.035,C.ink,0)}}
  const d=mesh(new T.SphereGeometry(.62,36,16,0,Math.PI*2,0,1.0),C.cream,g,.03);d.material=new T.MeshToonMaterial({color:C.cream,gradientMap:gm,side:T.DoubleSide});d.position.set(.62,.25,.45);d.rotation.set(-1.9,0,-.5);sph(.16,C.coral,g,[0,1.3,0]);
  for(let i=1;i<4;i++)for(const sd of[0,1]){const t=mesh(new T.TorusGeometry(.32*i+.1,.05,10,24,1.1),C.saf,g,.022);t.position.set(0,1.3,0);t.rotation.z=(sd?Math.PI:0)-.55}g.rotation.set(.06,-.35,0);g.position.y=.05}
 if(name==='services'){const P=[[0,0,0,C.saf,.66],[-1.45,.75,0,C.teal,.5],[1.45,.75,0,C.coral,.5],[-1.2,-1.1,.2,C.indigo,.5],[1.2,-1.1,.2,C.teal,.5]];P.slice(1).forEach(p=>link([0,0,0],[p[0],p[1],p[2]],.06,C.ink,0));P.forEach(p=>{const q=new T.Group();q.position.set(p[0],p[1],p[2]);q.rotation.set(.38,-.6,0);g.add(q);const e=p[4]*1.5;rbox(e*.9,e*.9,e*.95,.07,p[3],q,[0,0,0],.04);for(let i=0;i<2;i++)rbox(e*.5,.07,.03,.03,C.ink,q,[-e*.08,.12-i*.22,e*.49],0)});g.rotation.y=.1}
 if(name==='robot'){const W0=C.cream;rbox(1.75,1.25,1,.28,W0,g,[0,.65,0]);rbox(1.4,.82,.1,.2,C.ink,g,[0,.66,.52],0);for(const x of[-.34,.34]){const e=new T.Mesh(new T.SphereGeometry(.15,20,14),new T.MeshBasicMaterial({color:C.saf}));e.position.set(x,.7,.58);e.scale.z=.4;g.add(e)}cyl(.035,.035,.4,C.ink,g,[0,1.5,0],null,0);sph(.13,C.coral,g,[0,1.72,0]);
  rbox(1.25,1.05,.8,.2,C.teal,g,[0,-.72,0]);const e=cyl(.2,.2,.08,C.saf,g,[0,-.65,.44],[Math.PI/2,0,0],.02,6);link([-.72,-.45,0],[-1.25,.1,.25],.13,W0,.028);sph(.19,C.coral,g,[-1.32,.24,.28]);link([.72,-.45,0],[1.15,-1.0,.2],.13,W0,.028);sph(.19,C.coral,g,[1.2,-1.12,.22]);link([-.3,-1.35,0],[-.3,-1.65,0],.15,W0,.028);link([.3,-1.35,0],[.3,-1.65,0],.15,W0,.028);g.rotation.set(.08,-.35,.03)}
 if(name==='trading'){const d=[[-1.5,-.7,.7,0],[-1,-.35,1,0],[-.5,-.65,.7,1],[0,-.1,1.3,0],[.5,.35,1,0],[1,.15,.8,1],[1.5,.75,1.3,0]];
  rbox(3.9,.16,1.1,.07,C.ink,g,[0,-1.65,0],0);d.forEach((a,i)=>{const c=a[3]?C.coral:C.teal;cyl(.045,.045,a[2]+.8,C.ink,g,[a[0],a[1],0],null,0);rbox(.36,a[2],.36,.06,c,g,[a[0],a[1],0])});
  const b=mesh(new T.TorusGeometry(.42,.11,16,40),C.saf,g,.03);b.position.set(-1.0,1.25,.3);const b2=cyl(.36,.36,.1,C.cream,g,[-1.0,1.25,.3],[Math.PI/2,0,0],.0);cyl(.035,.035,.3,C.ink,g,[-1,1.36,.38],null,0);const hh=cyl(.035,.035,.24,C.ink,g,[-.91,1.22,.38],[0,0,1.2],0);g.rotation.set(.12,-.42,0)}
 if(name==='studio'){rbox(3,1.95,.42,.14,C.coral,g,[0,-.4,0]);const tr=new T.Shape();tr.moveTo(-.32,-.42);tr.lineTo(.45,0);tr.lineTo(-.32,.42);tr.closePath();const tg=new T.ExtrudeGeometry(tr,{depth:.14,bevelSize:.05,bevelThickness:.04,bevelSegments:2});const tm=mesh(tg,C.cream,g,.03);tm.position.set(0,-.4,.2);
  const cl=new T.Group();cl.position.set(-1.5,.72,0);cl.rotation.z=.3;g.add(cl);rbox(3,.42,.42,.06,C.ink,cl,[1.5,0,0],0);for(let i=0;i<5;i++){const m=rbox(.3,.42,.44,.02,C.cream,cl,[.35+i*.58,0,.01],0);m.geometry=m.geometry.clone();m.geometry.applyMatrix4(new T.Matrix4().makeShear(0,0,.35,0,0,0))}
  cyl(.12,.12,.5,C.saf,g,[-1.42,.66,0],[Math.PI/2,0,0],.03);g.rotation.set(.12,-.42,.04)}
 if(name==='engine'){const gear=(r,n,c,pos,rz)=>{const s=new T.Shape(),N=n*4;for(let i=0;i<N;i++){const a=(i-.5)/N*Math.PI*2+rz,q=(i%4<2)?r*1.2:r*.95;const x=Math.cos(a)*q,y=Math.sin(a)*q;i?s.lineTo(x,y):s.moveTo(x,y)}s.closePath();const o=new T.Path();o.absarc(0,0,r*.42,0,Math.PI*2,true);s.holes.push(o);const ge=new T.ExtrudeGeometry(s,{depth:.36,bevelSize:.05,bevelThickness:.05,bevelSegments:2,curveSegments:30});const m=mesh(ge,c,g,.035);m.position.set(...pos);return m};
  gear(1.02,10,C.indigo,[-.62,-.35,-.2],0);gear(.66,8,C.saf,[1.12,.62,-.2],.2);
  const b=new T.Shape();[[.1,.62],[-.38,-.1],[-.04,-.1],[-.16,-.68],[.38,.12],[.04,.12]].forEach((p,i)=>i?b.lineTo(p[0]*1.25,p[1]*1.25):b.moveTo(p[0]*1.25,p[1]*1.25));b.closePath();const bm=mesh(new T.ExtrudeGeometry(b,{depth:.16,bevelSize:.04,bevelThickness:.04,bevelSegments:2}),C.coral,g,.03);bm.position.set(-.62,-.35,.3);g.rotation.set(.1,-.4,0)}
 r.render(s,cam)}
