import * as T from 'three';
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js';
import {pose} from './printerMotion';

// Replace this factory to change the mechanical styling. All dimensions and
// motions are local to the drawing. Nothing here describes a printable machine.
export function createRig(scene, layout, light){
  const {width:w,depth:d,height:h,unit:u,cx,cy,outline,tools,bedMoves}=layout;
  const group=new T.Group(), bed=new T.Group(), bridge=new T.Group();
  const beam=new T.Group(), carriage=new T.Group(), tips=[];
  group.add(bed,bridge);bridge.add(beam);beam.add(carriage);scene.add(group);
  const metal=(color,m=.36,r=.51)=>new T.MeshStandardMaterial({color,metalness:m,roughness:r});
  const aluminium=metal(0xaab6bb,.51,.35),facing=metal(0xdbe2e2,.28,.41);
  const graphite=metal(0x424c53),rubber=metal(0x19232a,.12,.72);
  const groove=metal(0x27323a),copper=metal(0xd79e58,.46,.35);
  const detail=new T.MeshBasicMaterial({color:light?0x008959:0x59e5a5});
  const part=(parent,geometry,material,x,y,z)=>{
    const mesh=new T.Mesh(geometry,material);
    mesh.position.set(x,y,z);parent.add(mesh);return mesh;
  };
  const box=(parent,mat,width,height,depth,x,y,z,r=0)=>
    part(parent,r?new RoundedBoxGeometry(width,height,depth,2,r):new T.BoxGeometry(width,height,depth),mat,x,y,z);
  const rod=(parent,mat,r,length,x,y,z,axis='y')=>{
    const mesh=part(parent,new T.CylinderGeometry(r,r,length,20),mat,x,y,z);
    if(axis==='x')mesh.rotation.z=Math.PI/2;
    if(axis==='z')mesh.rotation.x=Math.PI/2;
    return mesh;
  };

  // A free-standing open column assembly keeps the part visible from the front.
  const trackWidth=w+37*u, columnX=w/2+18*u, columnZ=bedMoves?0:-d/2+5*u;
  const top=h+46*u, base=-20*u;
  const deckWidth=w+16*u, deckDepth=d+11*u;
  for(const sign of [-1,1]){
    const x=sign*columnX;
    box(group,graphite,16*u,top-base,17*u,x,(top+base)/2,columnZ,2*u);
    box(group,aluminium,12*u,top-base-6*u,2*u,x,(top+base)/2,columnZ+8*u);
    box(group,groove,5*u,top-base-6*u,1*u,x,(top+base)/2,columnZ+9.4*u);
    rod(group,aluminium,1.7*u,top-base-11*u,x,top/2+base/2,columnZ+11*u);
    box(group,rubber,18*u,5*u,20*u,x,top,columnZ,1.4*u);
    box(group,rubber,22*u,15*u,32*u,x,base+3*u,columnZ,2*u);
    box(group,graphite,12*u,13*u,deckDepth,x,base,0,1.5*u);
    for(const front of [-1,1]){
      box(group,rubber,19*u,8*u,24*u,x,base-8*u,front*(d/2-7*u),2*u);
      if(sign<0)box(group,graphite,trackWidth,15*u,13*u,0,base,front*(d/2-u),2*u);
    }
    box(bridge,graphite,21*u,22*u,26*u,x,26*u,columnZ+4*u,2*u);
    box(bridge,aluminium,15*u,13*u,2*u,x,27*u,columnZ+17*u,1*u);
    if(bedMoves){
      rod(group,aluminium,2*u,deckDepth,sign*w*.32,-10*u,0,'z');
      box(bed,graphite,14*u,9*u,d*.6,sign*w*.32,-9*u,0,2*u);
    }else{
      box(bridge,graphite,9*u,10*u,d+9*u,x,28*u,0,1.5*u);
      rod(bridge,aluminium,2.3*u,d+12*u,x,34*u,0,'z');
      box(bridge,rubber,13*u,16*u,12*u,x,29*u,d/2+2*u,1.8*u);
    }
    box(beam,groove,17*u,20*u,22*u,x,30*u,0,2*u);
    rod(beam,aluminium,3.6*u,1.5*u,x,31*u,11*u,'z');
    rod(beam,rubber,1.4*u,2*u,x,31*u,11*u,'z');
  }
  box(group,aluminium,trackWidth,8*u,10*u,0,top-4*u,columnZ-3*u,1.2*u);
  box(group,groove,trackWidth-12*u,2*u,2*u,0,top-4*u,columnZ+2.3*u);
  box(group,groove,deckWidth,4*u,deckDepth*.94,0,base+1*u,0,2*u);
  box(group,rubber,w*.4,3*u,2*u,0,base,d/2+6*u,.9*u);
  box(group,detail,16*u,1.5*u,1*u,w*.4,base,d/2+6*u,.3*u);

  // Project a neutral engineering grid onto the bed polygon, including
  // non-rectangular plates and layouts whose origin is at the centre.
  const surface=document.createElement('canvas');surface.width=surface.height=768;
  const c=surface.getContext('2d');
  const fill=c.createLinearGradient(0,0,700,768);
  fill.addColorStop(0,'#68767b');fill.addColorStop(1,'#343f46');
  c.fillStyle=fill;c.fillRect(0,0,768,768);
  const step=Math.pow(10,Math.floor(Math.log10(Math.min(w,d)/9)));
  for(const [len,axis] of [[w,0],[d,1]]){
    const pitch=Math.max(step, Math.ceil(len/(21*step))*step);
    for(let j=0;j<len/pitch;j++){
      const t=j*pitch/len*768;
      c.strokeStyle=j%5?'#d6e4e544':'#d6e4e588';c.lineWidth=j%5?1:1.6;
      c.beginPath();c.moveTo(axis?0:t,axis?768-t:0);c.lineTo(axis?768:t,axis?768-t:768);c.stroke();
    }
  }
  const texture=new T.CanvasTexture(surface);texture.colorSpace=T.SRGBColorSpace;
  texture.anisotropy=4;
  const shape=new T.Shape(outline.map(([x,y])=>new T.Vector2(x-cx,y-cy)));
  const face=new T.ShapeGeometry(shape);
  const pos=face.getAttribute('position'),uv=face.getAttribute('uv');
  for(let i=0;i<pos.count;i++)uv.setXY(i,pos.getX(i)/w+.5,pos.getY(i)/d+.5);
  const plate=part(bed,face,new T.MeshStandardMaterial({map:texture,roughness:.8,side:T.DoubleSide}),0,0,0);
  plate.rotation.x=-Math.PI/2;plate.receiveShadow=true;
  const deck=part(bed,new T.ExtrudeGeometry(shape,{depth:5*u,bevelEnabled:false}),graphite,0,-5.1*u,0);
  deck.rotation.x=-Math.PI/2;
  const rim=new T.LineLoop(new T.BufferGeometry().setFromPoints(outline.map(([x,y])=>
    new T.Vector3(x-cx,.12*u,cy-y))),new T.LineBasicMaterial({color:0x9eafb1}));
  bed.add(rim);

  // Cross slide and interchangeable heater blocks. Offset values come from
  // the profile; spacing is schematic when the device supplies no offsets.
  box(beam,graphite,trackWidth,10*u,8*u,0,29*u,-4*u,1.1*u);
  rod(beam,aluminium,2.6*u,trackWidth,0,36*u,0,'x');
  rod(beam,aluminium,1.65*u,trackWidth,0,24*u,1*u,'x');
  const allX=tools.map(t=>t.offset[0]), allY=tools.map(t=>t.offset[1]);
  const left=Math.min(0,...allX), right=Math.max(0,...allX);
  const front=Math.min(0,...allY),back=Math.max(0,...allY);
  const cw=Math.max(33*u,right-left+19*u), cd=Math.max(21*u,back-front+15*u);
  const midX=(left+right)/2,midZ=-(front+back)/2;
  box(carriage,rubber,cw+3*u,25*u,cd+4*u,midX,28*u,midZ,3.5*u);
  box(carriage,facing,cw,21*u,cd,midX,28*u,midZ+3.8*u,2.5*u);
  box(carriage,groove,cw-5*u,16*u,2*u,midX,28*u,midZ+cd/2+4*u,1*u);
  const vents=Math.min(18,Math.round(cw/u/4));
  for(let i=0;i<vents;i++)box(carriage,graphite,1.3*u,10*u,1.2*u,
    midX+(i-(vents-1)/2)*3*u,28*u,midZ+cd/2+5.4*u,.4*u);
  box(carriage,detail,10*u,1.3*u,1*u,midX,38*u,midZ+cd/2+4*u,.4*u);
  const scale=Math.min(u,.76*w/Math.max(1,tools.length)/12);
  for(const tool of tools){
    const [x,y]=tool.offset;
    const size=T.MathUtils.clamp(Math.sqrt((tool.diameter_mm||.4)/.4),.65,1.4);
    rod(carriage,aluminium,4.1*scale,8*u,x,13*u,-y);
    box(carriage,graphite,10*scale,5.5*u,10*scale,x,8.4*u,-y,1*u);
    const tip=part(carriage,new T.CylinderGeometry(3.6*scale,size*scale,5.5*u,18),copper,x,2.75*u,-y);
    const ring=rod(carriage,detail,4.4*scale,1.5*u,x,12.4*u,-y);
    tips.push({tip,ring});
  }
  const point=part(carriage,new T.SphereGeometry(2.35*u,16,12),
    new T.MeshBasicMaterial({color:0xfff4d6,depthTest:false,transparent:true}),0,0,0);
  point.renderOrder=12;
  const materials=new Set();
  group.traverse(obj=>{if(obj.material&&obj!==point)materials.add(obj.material)});
  const radarGroup=new T.Group(), outerRadarRing=new T.Group();
  group.add(radarGroup);radarGroup.add(outerRadarRing);
  radarGroup.position.y=base-9*u;
  const green=light?0x087b4f:0x48de95;
  function band(parent,radius,width,color,opacity){
    const mat=new T.MeshBasicMaterial({color,transparent:true,opacity,depthWrite:false,side:T.DoubleSide});
    const ring=part(parent,new T.RingGeometry(radius-width,radius,192),mat,0,0,0);
    ring.rotation.x=-Math.PI/2;
    return ring;
  }
  const radius=Math.max(w,d)*.79;
  band(radarGroup,radius*.84,.7*u,green,.21);
  band(radarGroup,radius*.94,.8*u,green,.42);
  const rimGlow=band(outerRadarRing,radius,1.6*u,light?green:0x6ce9bd,.5);
  // A short index arc makes the slow rotation legible between equal ticks.
  const indexArc=part(outerRadarRing,new T.RingGeometry(radius-2.4*u,radius,32,1,-1.47,.29),
    new T.MeshBasicMaterial({color:light?green:0x91f8cf,side:T.DoubleSide,transparent:true,depthWrite:false,opacity:.94}),0,.1*u,0);
  indexArc.rotation.x=-Math.PI/2;
  const ticks=[];
  for(let i=0;i<72;i++){
    const a=i*Math.PI/36;
    for(const r of [radius-2*u,radius-(i%6?7:15)*u])
      ticks.push(new T.Vector3(r*Math.cos(a),0,r*Math.sin(a)));
  }
  outerRadarRing.add(new T.LineSegments(new T.BufferGeometry().setFromPoints(ticks),
    new T.LineBasicMaterial({color:green,transparent:true,opacity:.88,depthWrite:false})));
  const cutRing=new T.Group();
  bed.add(cutRing);
  const cut=band(cutRing,1,.018,light?0x05775f:0x91f8cf,.8);
  band(cutRing,1,.08,green,.12);
  band(cutRing,1,1,green,.045);
  const halo=part(point,new T.SphereGeometry(6*u,20,14),
    new T.MeshBasicMaterial({color:0xffbf72,transparent:true,opacity:.36,depthTest:false,depthWrite:false}),0,0,0);
  halo.renderOrder=11;
  const lamp=new T.PointLight(0xffd7a8,0,46*u,0);
  point.add(lamp);lamp.position.y=5*u;
  function effects(active,t,cutY,bounds,extruding){
    point.visible=cutRing.visible=radarGroup.visible=active;
    lamp.intensity=0;
    detail.color.setHex(light?0x008959:0x59e5a5);
    if(!active)return;
    const pulse=Math.sin(t*2.6),heat=Math.sin(t*(extruding?18:7));
    outerRadarRing.rotation.y=t*Math.PI/50;
    rimGlow.material.opacity=.52+.16*pulse;
    cut.material.opacity=.78+.18*pulse;
    const {min,max}=bounds||{min:{x:-w*.39,z:-d*.39},max:{x:w*.39,z:d*.39}};
    cutRing.position.set((max.x+min.x)/2,cutY+.25*u,(max.z+min.z)/2);
    cutRing.scale.set((max.x-min.x)/2+9*u,1,(max.z-min.z)/2+9*u);
    halo.scale.setScalar(1+.17*heat);
    lamp.intensity=1.2+.3*heat;
    detail.color.multiplyScalar(1.2+.6*pulse);
    return outerRadarRing.rotation.y;
  }
  const home=[cx-w*.33,cy+d*.36,h*.90];
  function move(xyz,active){
    const here=xyz||home;
    const p=pose(layout,here,active);
    bed.position.z=p.bedZ;
    carriage.position.x=p.blockX;
    bridge.position.y=p.beamY;
    beam.position.z=p.beamZ;
    point.visible=!!xyz;
    const [dx,dy]=tools[active]?.offset||[0,0];
    point.position.set(dx,0,-dy);
    tips.forEach(({ring},i)=>{ring.visible=i===active});
  }
  function transparent(enabled){
    for(const mat of materials){
      mat.transparent=enabled;
      mat.opacity=enabled ? (mat===plate.material ? .12 : mat===rim.material ? .46 : .105) : 1;
      mat.depthWrite=!enabled;
      mat.needsUpdate=true;
    }
    plate.receiveShadow=!enabled;
  }
  move(null,null);
  return {bed,group,move,transparent,effects};
}
