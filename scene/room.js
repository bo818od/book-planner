import * as T from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

const scene = new T.Scene();
scene.background = new T.Color(0xc9b69d);
const renderer = new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});
renderer.setSize(1200,720);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = T.PCFShadowMap;
renderer.toneMapping = T.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.08;
document.body.append(renderer.domElement);

const group = (x,y,z,parent=scene) => {
  const node = new T.Group(); node.position.set(x,y,z); parent.add(node); return node;
};
const material = (color, roughness=.65, extra={}) => new T.MeshStandardMaterial({color,roughness,...extra});
let randomState = 37;
const random = () => (randomState = (Math.imul(randomState,1664525)+1013904223)>>>0) / 4294967296;

function surface(kind) {
  const canvas = document.createElement('canvas'); canvas.width=512; canvas.height=512;
  const ctx=canvas.getContext('2d');
  ctx.fillStyle=kind==='wood'?'#b7a18b':'#b8b5ae'; ctx.fillRect(0,0,512,512);
  if (kind==='wood') {
    for(let i=0;i<2200;i++) {
      const y=random()*512, start=random()*512, width=18+random()*220;
      ctx.strokeStyle=i%2?'rgba(50,22,7,.10)':'rgba(255,244,218,.16)';
      ctx.lineWidth=.2+random()*1.5;
      ctx.beginPath(); ctx.moveTo(start,y);
      ctx.bezierCurveTo(start+width*.3,y+3,start+width*.7,y-4,start+width,y+1); ctx.stroke();
    }
  } else if(kind==='pages') {
    for(let y=0;y<512;y+=4) {
      ctx.fillStyle='rgba(52,43,33,'+(.06+random()*.18)+')'; ctx.fillRect(0,y,512,.8+random()*.8);
    }
  } else {
    const pixels=ctx.getImageData(0,0,512,512);
    for(let i=0;i<pixels.data.length;i+=4) {
      const shade=(random()-.5)*44 + (i%8===0?6:-6);
      for(let c=0;c<3;c++) pixels.data[i+c]+=shade;
    }
    ctx.putImageData(pixels,0,0);
  }
  const tex=new T.CanvasTexture(canvas); tex.colorSpace=T.SRGBColorSpace; tex.anisotropy=8; return tex;
}
const woodTexture=surface('wood'), clothTexture=surface('cloth'), edgeTexture=surface('pages');
const oak=material(0xb98e6d,.47,{map:woodTexture,bumpMap:woodTexture,bumpScale:.017});
const walnut=material(0x805b45,.53,{map:woodTexture,bumpMap:woodTexture,bumpScale:.014});
const darkWood=material(0x71503b,.61,{map:woodTexture});
const gold=material(0xdcb16e,.36,{metalness:.44});
const paper=material(0xf4e6cc,.89);
const edge=material(0xe6daca,.93,{map:edgeTexture,bumpMap:edgeTexture,bumpScale:.008});
const cloth=(color)=>material(color,.79,{map:clothTexture,bumpMap:clothTexture,bumpScale:.009});
const bindings=[cloth(0x794839),cloth(0x5b6544),cloth(0x33575b),cloth(0x9a754a),cloth(0x725448),cloth(0x454b58)];
const mainCloth=cloth(0x6c4033), inner=material(0xe4d5ba,.85);

function mesh(geometry, mat, parent, x,y,z) {
  const item=new T.Mesh(geometry,mat); item.position.set(x,y,z); item.castShadow=true; item.receiveShadow=true; parent.add(item); return item;
}
function box(parent,x,y,z,w,h,d,mat,r=.018) {
  return mesh(new RoundedBoxGeometry(w,h,d,3,Math.min(r,w/3,h/3,d/3)),mat,parent,x,y,z);
}
function line(parent,x,y,z,w,d,mat=gold) { return box(parent,x,y,z,w,.003,d,mat,.001); }
function pin(parent,x,y,z,size=.023) {
  return mesh(new T.SphereGeometry(size,20,12),gold,parent,x,y,z);
}
function spine(parent,x,y,z,r,depth,mat) {
  const shell=mesh(new T.CylinderGeometry(r,r,depth,42,1,false,Math.PI,Math.PI),mat,parent,x,y,z);
  shell.rotation.x=Math.PI/2;
}
function volume(parent,w,d,thick,mat,large=false) {
  box(parent,0,.026,0,w,.052,d,mat,.023);
  box(parent,.022,.052+thick*.5,0,w-.06,thick,d-.065,[edge,edge,paper,paper,edge,edge],.019);
  box(parent,0,.078+thick,0,w,.052,d,mat,.023);
  spine(parent,-w/2+.044,(thick+.104)/2,0,(thick+.104)/2,d*.992,mat);
  if(large) {
    const y=thick+.106;
    for(const z of [-d*.41,d*.41]) line(parent,0,y,z,w*.84,.011);
    for(const x of [-w*.415,w*.415]) line(parent,x,y,0,.011,d*.85);
  }
}

box(scene,0,-.10,0,40,.18,40,material(0x9a7a5f),.01);
box(scene,0,4,-2.38,28,10,.18,material(0xc7af94,.96),.015);
box(scene,0,.12,-2.27,24,.24,.11,walnut);
box(scene,0,.91,1.27,8.1,.18,3.9,oak,.063);
box(scene,0,.76,3.1,7.85,.18,.13,walnut);
for(const x of [-3.75,3.75]) for(const z of [-.49,2.98]) box(scene,x,.38,z,.22,.76,.22,walnut);

const cabinet=group(-2.82,0,-1.61);
for(const x of [-1.23,1.23]) {
  box(cabinet,x,1.54,0,.13,3.08,.91,walnut,.022);
  box(cabinet,x,1.59,.468,.06,2.98,.035,oak,.012);
}
box(cabinet,0,1.55,-.43,2.49,3.04,.07,darkWood);
for(const y of [.15,1.10,2.06,3.09]) {
  box(cabinet,0,y,0,2.59,.10,.96,oak,.014);
  box(cabinet,0,y+.01,.477,2.61,.044,.04,walnut,.008);
}
let shelfVolume;
for(let row=0;row<3;row++) {
  let cursor=-1.10;
  for(let i=0;i<9;i++) {
    const thick=.115+random()*.135, height=.55+random()*.31, depth=.52+random()*.16;
    const boundWidth=thick+.104;
    if(cursor+boundWidth>1.12) break;
    const upright=group(cursor,.20+row*.955+height/2,.035,cabinet);
    upright.quaternion.setFromRotationMatrix(new T.Matrix4().makeBasis(
      new T.Vector3(0,0,-1),new T.Vector3(1,0,0),new T.Vector3(0,-1,0)));
    if(row===2 && i===4) shelfVolume=upright;
    volume(upright,depth,height,thick,bindings[(i+row*2)%bindings.length],true);
    cursor+=boundWidth+.023;
  }
}

const sign=group(-.32,2.65,-2.20);
box(sign,0,0,0,1.47,.44,.13,walnut,.029);
box(sign,0,0,.078,1.33,.31,.035,bindings[2],.017);
for(const x of [-.57,.57]) pin(sign,x,0,.102,.019);
const board=group(2.25,2.02,-2.20);
box(board,0,0,0,2.50,1.49,.15,walnut,.036);
box(board,0,0,.084,2.30,1.30,.035,material(0xc7ad86,.88),.015);
for(const x of [-.57,.57]) {
  box(board,x,-.035,.113,.94,1.03,.010,paper,.004);
  pin(board,x,.34,.135,.023);
  for(let n=0;n<3;n++) box(board,x,-.25-n*.055,.12,.60,.006,.003,material(0x9f8b75),.001);
}

for(let i=0;i<3;i++) {
  const stack=group(2.63,1.0+i*.209,.11-i*.07);
  stack.rotation.y=.14+i*.16;
  volume(stack,1.04-i*.06,.77-i*.035,.105,bindings[(i+1)%bindings.length],true);
}
const headset=group(1.78,1.077,2.12);
headset.rotation.set(-Math.PI/2,0,-.14);
const headphoneWood=material(0x986344,.51,{map:woodTexture,bumpMap:woodTexture,bumpScale:.006});
const leather=cloth(0x6c4932);
const pads=material(0x28201c,.86,{map:clothTexture,bumpMap:clothTexture,bumpScale:.006});
const metal=material(0xaa9d82,.32,{metalness:.56});
const wire=material(0x28231f,.54);
const grilleCanvas=document.createElement("canvas");
grilleCanvas.width=128; grilleCanvas.height=128;
const grilleContext=grilleCanvas.getContext("2d");
grilleContext.fillStyle="#26221d";
grilleContext.fillRect(0,0,128,128);
for(let y=2;y<128;y+=5){
  for(let x=2;x<128;x+=5){
    const center=x+(y%2?2.5:0);
    grilleContext.fillStyle="#827968";
    grilleContext.beginPath();
    grilleContext.arc(center,y,1.67,0,Math.PI*2);
    grilleContext.fill();
    grilleContext.fillStyle="#191615";
    grilleContext.beginPath();
    grilleContext.arc(center,y+.42,1.28,0,Math.PI*2);
    grilleContext.fill();
  }
}
const grilleMap=new T.CanvasTexture(grilleCanvas);
grilleMap.colorSpace=T.SRGBColorSpace;
grilleMap.anisotropy=8;
const grilleMat=material(0xffffff,.77,{map:grilleMap});

function headphoneArc(radius,thickness,depth,mat){
  const a=.12,b=Math.PI-.12;
  const path=new T.Shape();
  path.absarc(0,.36,radius,a,b,false);
  path.lineTo(Math.cos(b)*(radius-thickness),.36+Math.sin(b)*(radius-thickness));
  path.absarc(0,.36,radius-thickness,b,a,true);
  path.closePath();
  return mesh(new T.ExtrudeGeometry(path,{depth,curveSegments:48,bevelEnabled:true,
    bevelSegments:3,bevelSize:.008,bevelThickness:.008}),mat,headset,0,0,-depth/2);
}

headphoneArc(.434,.076,.122,leather);
headphoneArc(.431,.011,.127,headphoneWood);

function headphoneLine(points,radius,mat){
  const curve=new T.CatmullRomCurve3(points.map(point=>new T.Vector3(...point)));
  return mesh(new T.TubeGeometry(curve,52,radius,8,false),mat,headset,0,0,0);
}
function earDisc(x,y,z,radius,thickness,mat){
  const item=mesh(new T.CylinderGeometry(radius,radius,thickness,64),mat,headset,x,y,z);
  item.rotation.x=Math.PI/2;
  return item;
}
for(const side of [-1,1]){
  const x=side*.43,y=.14;
  headphoneLine([[side*.409,.45,0],[side*.431,.31,.004],[x,.22,.003]],.019,metal);
  box(headset,side*.424,.34,.007,.065,.083,.054,pads,.013);
  earDisc(x,y,-.019,.215,.1,pads);
  earDisc(x,y,.045,.204,.055,headphoneWood);
  earDisc(x,y,.078,.154,.014,grilleMat);
  const ring=mesh(new T.TorusGeometry(.177,.022,16,64),headphoneWood,headset,x,y,.081);
  ring.receiveShadow=true;
  headphoneLine([[x,-.061,.002],[x,-.145,-.062],[side*.26,-.235,-.064],[.13,-.36,-.064]],.010,wire);
}
headphoneLine([[.13,-.36,-.064],[.42,-.45,-.064],[.52,-.28,-.064],[.42,-.18,-.064],
 [.27,-.26,-.064],[.36,-.52,-.064],[.58,-.53,-.064],[.60,-.40,-.064]],.014,wire);
headphoneLine([[.598,-.409,-.063],[.648,-.355,-.060],[.677,-.326,-.06]],.015,metal);
headphoneLine([[.677,-.326,-.06],[.707,-.302,-.057]],.01,gold);
const notes=group(-2.06,1.002,2.22);
for(let i=0;i<2;i++) {
  const leaf=group(i*.14,i*.004,-i*.17,notes);
  leaf.rotation.y=i*.24-.18;
  const geometry = new T.PlaneGeometry(.78,.67,15,15);
  geometry.rotateX(-Math.PI/2);
  const points=geometry.attributes.position;
  for(let j=0;j<points.count;j++) {
    const curl=Math.max(0,points.getZ(j)/.335)**4;
    points.setY(j,.002+curl*(.008+.068*Math.max(0,points.getX(j)/.39)**3));
  }
  geometry.computeVertexNormals();
  mesh(geometry,material(i?0xf1d782:0xe9dcc5,.94,{side:T.DoubleSide}),leaf,0,0,0);
}

const w=1.68,d=1.89,book=group(0,1.005,1.57);
box(book,0,.023,0,w,.046,d,mainCloth,.018);
box(book,.026,.116,0,w-.075,.15,d-.09,[edge,edge,paper,paper,edge,edge],.016);
spine(book,-w/2+.065,.108,0,.107,d*.994,mainCloth);
const hinge=group(-w/2+.065,.193,0,book);
const coverCenter=w/2-.065;
box(hinge,coverCenter,.027,0,w,.051,d,mainCloth,.023);
box(hinge,coverCenter,-.009,0,w-.10,.012,d-.085,inner,.006);
for(const x of [coverCenter-w*.418,coverCenter+w*.418]) line(hinge,x,.055,0,.009,d*.87);
for(const z of [-d*.433,d*.433]) line(hinge,coverCenter,.055,z,w*.842,.009);
for(const x of [-.64,.66]) for(const z of [-.76,.76]) {
  line(hinge,coverCenter+x,.056,z,.068,.014);
  line(hinge,coverCenter+x,.056,z,.014,.068);
}
const ribbon=group(.36,.045,.95,book);
box(ribbon,0,0,.10,.074,.012,.24,bindings[0],.005);

const hemi=new T.HemisphereLight(0xffedde,0x5a4334,2.05); scene.add(hemi);
const key=new T.DirectionalLight(0xffe1bb,2.5);
key.position.set(-2.6,7.5,4.2); key.target.position.set(0,1,0); scene.add(key,key.target);
key.castShadow=true;
Object.assign(key.shadow.camera,{left:-6,right:6,top:6,bottom:-6,near:.1,far:18});
key.shadow.mapSize.set(2048,2048); key.shadow.normalBias=.022; key.shadow.bias=-.0002; key.shadow.radius=4; key.shadow.intensity=.58;
const fill=new T.DirectionalLight(0xd8e5ff,.63); fill.position.set(3.2,4,1.4); scene.add(fill);

const camera=new T.PerspectiveCamera(36,5/3,.05,45);
const start=new T.PerspectiveCamera(36,5/3,.05,45);
start.position.set(0,3.35,6.76); start.lookAt(0,1.37,.25);
const end=new T.PerspectiveCamera(36,5/3,.05,45);
end.position.set(-.775,4.93,1.57); end.up.set(0,0,-1); end.lookAt(-.775,1.1,1.57);
const ease=(value)=>value*value*(3-2*value);

const shelfEnd=new T.PerspectiveCamera(36,5/3,.05,45);
shelfEnd.position.set(-1.65,2.67,2.25); shelfEnd.lookAt(-1.64,2.36,-1.25);
const shelfOrigin=shelfVolume.position.clone();
const shelfOrientation=shelfVolume.quaternion.clone();
const pullRotation=new T.Quaternion().setFromAxisAngle(new T.Vector3(0,1,0),-.24);

window.drawShelf=(progress=0)=>{
  const travel=ease(progress);
  const pull=ease(T.MathUtils.clamp((progress-.20)/.55,0,1));
  const turn=ease(Math.max(0,(progress-.75)/.25));
  camera.position.lerpVectors(start.position,shelfEnd.position,travel);
  camera.quaternion.slerpQuaternions(start.quaternion,shelfEnd.quaternion,travel);
  shelfVolume.position.copy(shelfOrigin);
  shelfVolume.position.z+=.88*pull;
  shelfVolume.position.x-=.07*turn;
  shelfVolume.position.y+=.09*turn;
  shelfVolume.quaternion.copy(shelfOrientation).premultiply(new T.Quaternion().slerp(pullRotation,turn));
  book.rotation.y=.18;
  hinge.rotation.z=0;
  renderer.render(scene,camera);
};

window.drawRoom=(progress=0)=>{
  shelfVolume.position.copy(shelfOrigin);
  shelfVolume.quaternion.copy(shelfOrientation);
  const travel=ease(progress);
  camera.position.lerpVectors(start.position,end.position,travel);
  camera.quaternion.slerpQuaternions(start.quaternion,end.quaternion,travel);
  book.rotation.y=.18*(1-travel);
  hinge.rotation.z=Math.PI*ease(Math.min(1,progress*1.07));
  renderer.render(scene,camera);
};

window.roomAnchors=()=>{
  const project=(p)=>{const q=new T.Vector3(...p).project(camera); return [(q.x+1)*50,(1-q.y)*50];};
  return Object.fromEntries(Object.entries({
    headset:[1.78,1.12,1.93], promptBook:[2.63,1.62,-.03], book:[0,1.25,1.43], shelf:[-2.82,3.08,-1.12], recommend:[-.32,2.65,-2.09],
    libraries:[1.68,1.98,-2.06], finished:[2.82,1.98,-2.06], paused:[-1.92,1.01,2.13],
    pageLeft:[-2.42,1.16,1.57],pageRight:[.85,1.16,1.57],
    pageTop:[-.775,1.16,.64],pageBottom:[-.775,1.16,2.5]
  }).map(([key,value])=>[key,project(value)]));
};
window.drawRoom();
