// Millimetres, with the plate in the XZ plane and its front edge at +Z.
// The viewport fallback is a drawing scale only. Never send it to a printer.
export function drawing(machine={}){
  const bed=machine.bed;
  const width=bed?.width||240, depth=bed?.depth||240;
  const height=machine.height_mm||Math.max(width,depth);
  const [ox,oy]=bed?.origin||[0,0], cx=ox+width/2, cy=oy+depth/2;
  const span=Math.max(width,depth,height);
  const unit=Math.min(2.4,Math.max(.2,Math.min(width,depth,height)/240));
  const tools=machine.tools||[];
  const spacing=Math.min(18*unit, width*.73/Math.max(1,tools.length));
  const mounts=tools.map((tool,i)=>({
    ...tool, offset:tool.offset_mm || [(i-(tools.length-1)/2)*spacing,0],
  }));
  return {width,depth,height,span,unit,cx,cy,tools:mounts,bedMoves:machine.kinematics==='bed_y',
    outline:bed?.outline||[[ox,oy],[ox+width,oy],[ox+width,oy+depth],[ox,oy+depth]],
    local:(x,y,z)=>[x-cx,z,cy-y]};
}

export function pose(layout, position, active){
  const [x,y,z]=layout.local(...position);
  const [dx,dy]=layout.tools[active]?.offset||[0,0];
  // Keep the selected tip on the path, including a Y-moving bed.
  return {blockX:x-dx, beamY:y, beamZ:layout.bedMoves?0:z+dy,
          bedZ:layout.bedMoves?-z-dy:0};
}

export function track(segments){
  let duration=0;
  const moves=[];
  for(const s of segments||[]){
    if(!Array.isArray(s)||s.length<6||!s.slice(0,6).every(Number.isFinite))continue;
    const distance=Math.hypot(s[3]-s[0],s[4]-s[1],s[5]-s[2]);
    if(!distance)continue;
    const speed=Number.isFinite(s[7])&&s[7]>0?s[7]:90;
    const start=duration;
    duration+=distance/speed;
    moves.push({s,start,end:duration});
  }
  // One cycle is illustrative. A machine layer update replaces it immediately.
  const period=Math.min(32,Math.max(4,duration));
  return {duration,period,moves};
}

export function atTime(trace,seconds){
  const {moves,period,duration}=trace;
  if(!moves.length)return null;
  const t=Math.max(0,seconds)%period/period*duration;
  let left=0,right=moves.length-1;
  while(left<right){
    const i=(left+right)>>1;
    if(moves[i].end<=t)left=i+1;
    else right=i;
  }
  const {s,start,end}=moves[left];
  const f=Math.max(0,Math.min(1,(t-start)/(end-start)));
  return {position:[0,1,2].map(i=>s[i]+(s[i+3]-s[i])*f),index:left,kind:s[6]??1};
}

export function motionSource(machine,job,state,printing){
  if(state!=='RUNNING'||!printing)return 'idle';
  if(machine?.position_mm)return 'position';
  if(job?.segments?.length&&job.height_mm!=null)return 'replay';
  return 'idle';
}
