import {t as tr} from './i18n.js';
import React, {lazy, Suspense, useEffect, useLayoutEffect, useRef, useState} from 'react';
import {
  ArrowUpRight, Box, Camera, CircleAlert, Fan, History, Layers,
  Lightbulb, Pause, Play, RefreshCw, WifiOff
} from 'lucide-react';
import {useCamera} from './useMonitor';
import {motionSource} from './printerMotion';
import './printer-home.css';

const PrinterCabin=lazy(()=>import('./PrinterCabin'));
const labels={
  get RUNNING() { return tr("打印中"); }, get PAUSE() { return tr("已暂停"); }, get PAUSED() { return tr("已暂停"); }, get PREPARE() { return tr("准备中"); }, get SLICING() { return tr("切片中"); },
  get IDLE() { return tr("待机"); }, get FINISH() { return tr("打印完成"); }, get COMPLETED() { return tr("打印完成"); }, get AWAITING_PLATE_CLEAR() { return tr("待清板"); },
  get FAILED() { return tr("打印失败"); }, get ERROR() { return tr("设备异常"); }, get CANCELLED() { return tr("已取消"); }, get OFFLINE() { return tr("设备离线"); },
  get UNAVAILABLE() { return tr("连接中断"); }, get UNCONFIGURED() { return tr("尚未配置"); }, get UNKNOWN() { return tr("状态未知"); }
};
const pad=n=>String(n).padStart(2,'0');
function clock(at){const d=new Date(at);return pad(d.getHours())+':'+pad(d.getMinutes())}
function duration(min){
  if(min==null)return '—';
  const n=Math.ceil(min);
  return n>=60?Math.floor(n/60)+(" " + tr("小时") + " ")+n%60+(" " + tr("分")):n+(" " + tr("分钟"));
}
function reading(value,suffix=''){return value==null?'—':Math.round(value)+suffix}
export function labelFor(m){
  if(m.error)return tr("连接中断");
  if(!m.row)return tr("读取状态");
  if(m.row.state==='UNAVAILABLE'&&m.row.message)return tr("状态不可用");
  if(m.refreshDelayed)return tr("页面刷新延迟");
  if(!m.live&&!['OFFLINE','UNAVAILABLE','UNCONFIGURED'].includes(m.row.state))
    return m.row.age==null?tr("时间待核实"):tr("数据已过期");
  return labels[m.row.state]||tr("状态未知");
}

function CameraView(){
  const {frame,unavailable}=useCamera();
  return <div className="camera-view" aria-label={tr("机内摄像头")}>
    {frame?<img alt={tr("机内快照")} src={frame}/>:<p role="status">{unavailable?tr("快照暂时不可用，正在重连"):tr("正在读取机内快照…")}</p>}
    <small>{tr("设备快照 · 每 5 秒刷新")}</small>
  </div>;
}

const sourceLabel={get reported() { return tr("设备上报"); },get device() { return tr("设备档案"); },get profile() { return tr("机型配置"); },get slice() { return tr("切片参数"); },get display() { return tr("显示配置"); }};
const mm=n=>Number.isFinite(n)?String(Number(n.toFixed(2))):'—';

// Reveal a changed tool inside the rack only. Polls with the same active
// tool leave a manually scrolled list and the user's 3D viewport alone.
function useActiveRack(active,count){
  const rack=useRef(null);
  useLayoutEffect(()=>{
    const panel=rack.current;
    if(!panel||active==null||!count)return;
    function reveal(){
      const selected=panel.querySelector('[data-active=true]');
      if(!selected||panel.scrollHeight<=panel.clientHeight)return;
      const bounds=panel.getBoundingClientRect(),item=selected.getBoundingClientRect();
      if(item.bottom>bounds.bottom)panel.scrollTop+=Math.ceil(item.bottom-bounds.bottom);
      else if(item.top<bounds.top)panel.scrollTop-=Math.ceil(bounds.top-item.top);
    }
    reveal();
    const observer=new ResizeObserver(reveal);
    observer.observe(panel);
    return ()=>observer.disconnect();
  },[active,count]);
  return rack;
}

function Gauges({m}){
  const temperatures=m.row?.temperatures||{}, machine=m.row?.machine||{};
  const gauges=(machine.tools||[]).map(t=>[t.sensor,tr("喷嘴 {0}", t.index+1),300,t.index]);
  if('bed' in temperatures)gauges.push(['bed',tr("热床"),110]);
  if('chamber' in temperatures)gauges.push(['chamber',tr("腔温"),70]);
  const rack=useActiveRack(m.live?machine.active:null,gauges.length);
  return <section className="telemetry" aria-label={tr("设备温度")}>
    <header><h2>{tr("设备温度")}</h2><button onClick={m.refresh} aria-label={tr("刷新机舱状态")} title={tr("按 AMS 或状态上报时间计算")}>
      <RefreshCw size={12}/>{m.live?reading(m.age,(" " + tr("秒前"))):tr("重新读取")}
    </button></header>
    {!gauges.length?<p className="empty-metrics">{tr("暂无温度读数")}</p>:
      <div ref={rack} className="temperature-grid" data-crowded={gauges.length>6} data-count={gauges.length} data-many={gauges.length>4}>
        {gauges.map(([key,title,max,index])=>{
          const value=temperatures[key],target=temperatures[key+'_target'];
          const fill=Math.max(0,Math.min(1,(value??0)/(target>0?target:max)));
          const path='M 7 48 A 41 41 0 0 1 89 48';
          return <div className="temperature" key={index??key} data-active={m.live&&index!=null&&index===machine.active}
            aria-label={title+' '+reading(value,'°C')} title={title+(target>0?(" " + tr("· 目标") + " ")+reading(target,'°C'):'')}>
            <div><svg viewBox="0 0 96 55" fill="none" aria-hidden="true">
              <path d={path} pathLength="1" stroke="var(--rim)"/>
              <path d={path} pathLength="1" stroke="var(--signal)" strokeDasharray={fill+' 1'} opacity={fill>0?1:0}/>
            </svg><strong>{reading(value,'°')}</strong></div>
            <span>{title}{target>0&&<small> / {reading(target,'°')}</small>}</span>
          </div>;
        })}
      </div>}
  </section>;
}

function MachineInfo({machine,live}){
  const {bed,height_mm:height,tools=[],active}=machine||{};
  const rack=useActiveRack(live?active:null,tools.length);
  if(!bed&&!tools.length)return null;
  return <section className="machine-info" aria-label={tr("设备参数")}>
    <header><h2>{tr("设备参数")}</h2><a href="#/onboarding">{tr("设备卡")} <ArrowUpRight size={13}/></a></header>
    {bed&&<div className="machine-dimensions" title={sourceLabel[bed.source]}>
      <span>{tr("成型空间")}</span><strong>{[bed.width,bed.depth,height].map(mm).join(' × ')} mm</strong>
    </div>}
    {tools.length>0&&<div ref={rack} className="tool-layout">{tools.map(t=>{
      const selected=live&&t.index===active;
      const origin=sourceLabel[t.diameter_source];
      const size=t.diameter_mm?'Ø'+mm(t.diameter_mm)+' mm':tr("口径未知");
      const title=[tr("喷嘴 {0}", t.index+1),size,origin,t.type,t.drive,selected?tr("当前喷嘴"):''].filter(Boolean).join(' · ');
      return <span className="tool-chip" data-active={selected} key={t.index} title={title} aria-label={title}>
        <i/><span>{tr("喷嘴 {0}", t.index+1)}</span><b>{size}</b>
      </span>;
    })}</div>}
  </section>;
}

function Switches({m}){
  const controls=m.row?.controls;
  const press=useRef(null);
  if(!controls&&!m.feedback)return null;
  const readonly=m.readonly||!Object.values(controls||{}).some(s=>s.enabled);
  const sw=(target,title,Icon)=>{
    const device=controls?.[target];
    if(!device)return null;
    const on=device.state==='on';
    const state=!m.live||device.state==='unknown'?tr("未知"):on?tr("开"):tr("关");
    const help=on?tr("关闭{0}",title):tr("开启{0}",title);
    const key=JSON.stringify([target,m.live,device.state,m.row?.task,m.row?.run_id,m.row?.state]);
    function activate(e){
      const start=press.current;
      press.current=null;
      if(e.detail&&start&&(start.key!==key||performance.now()-start.at>600))return;
      m.toggle(target);
    }
    return <button type="button" className="monitor-switch" key={target} data-target={target}
      onPointerDown={()=>{press.current={key,at:performance.now()}}}
      onPointerCancel={()=>{press.current={key:null}}}
      onContextMenu={e=>{e.preventDefault();press.current={key:null}}}
      onClick={activate} disabled={!m.canControl||!device.enabled}
      aria-pressed={m.live&&on} aria-label={title+' · '+state}
      title={readonly?tr("只读"):help+(target==='exhaust'?(" " + tr("· 遵循设备联动规则")):'')}>
      <Icon size={16}/><span>{title}</span><strong>{state}</strong><i/>
    </button>;
  };
  return <section className="monitor-controls">
    <header><h2>{readonly?tr("设备状态"):tr("设备控制")}</h2>
      {m.readonly?<small>{tr("当前入口只读")}</small>:readonly&&<small>{tr("只读")}</small>}
    </header>
    {sw('light',tr("机内照明"),Lightbulb)}
    {sw('exhaust',tr("外排风扇"),Fan)}
    {m.feedback&&<p role="status">{m.feedback}</p>}
  </section>;
}

function Slots({slots,stale}){
  return <section className="monitor-filaments" aria-label={tr("设备上报的耗材余量")}>
    {!slots?.length&&<span>{tr("暂无设备耗材读数")}</span>}
    {slots?.map((group,index)=><div className="monitor-spools" key={index}>
      <h2>{tr(group.name)}</h2>
      {group.slots.map((slot,i)=>{
        const value=slot.state==='empty'?tr("空槽"):slot.material||tr("未知");
        return <div className="monitor-spool" key={i} data-active={!stale&&slot.active}
          title={tr(group.name)+' · '+(i+1)+(" " + tr("号槽 ·") + " ")+value+(" " + tr("· 设备上报") + " ")+reading(slot.remain,'%')}>
          <i style={{backgroundColor:slot.color||'transparent'}} data-empty={!slot.color}/>
          <div><span>{value.split(' ')[0]}</span><small>{reading(slot.remain,'%')}</small></div>
        </div>;
      })}
    </div>)}
  </section>;
}


function Readout({m,onDiagnose}){
  const r=m.row||{},job=m.live?r.job:null;
  const state=labelFor(m),progress=r.progress;
  const label=!m.live?state:r.state==='AWAITING_PLATE_CLEAR'&&r.completed?tr("打印完成 · 等待清板"):state;
  const title=job?.name||r.task;
  const showMetadata=progress!=null||r.layer!=null||r.remaining!=null;
  const note=m.live?({
    UNCONFIGURED:tr("连接打印机后，机舱会显示当前任务。"),
    IDLE:tr("当前没有打印任务"),AWAITING_PLATE_CLEAR:tr("请在设备旁确认热床已清空"),
    PAUSED:tr("请检查设备提示"),PAUSE:tr("请检查设备提示"),
    FINISH:tr("等待实物检查"),COMPLETED:tr("等待实物检查"),
  })[r.state]:null;
  return <div className="monitor-readout" aria-label={tr("任务进度")}>
    <div className="monitor-state"><b/>{label}{!m.live&&showMetadata?(" " + tr("· 上次读数")):''}</div>
    {title&&<h1 title={title}>{job?
      <a href={'#/projects/'+job.project+'/'+job.revision}>{title}<ArrowUpRight size={18}/></a>:title}</h1>}
    {job&&<small className="mission-number" title={job.id}>{job.project} / {job.revision} {tr("· 第 {0} 盘",job.plate)}</small>}
    {showMetadata&&<div className="percent"><strong>{reading(progress)}</strong><span>%</span></div>}
    {showMetadata&&<div className="print-meta">
      <div><span>{tr("层数")}</span><strong>{reading(r.layer)} <em>/ {reading(r.total_layers)}</em></strong>
        {job?.height_mm!=null&&<small>{job.height_mm.toFixed(2)} mm</small>}
      </div>
      {m.live&&r.remaining!=null&&<><div><span>{tr("剩余")}</span><strong>{duration(r.remaining)}</strong></div>
        <div><span>{tr("预计完成")}</span><strong>{clock(m.at+r.remaining*60000)}</strong></div></>}
    </div>}
    {note&&<p>{note}</p>}
    {!m.live&&!m.error&&r.message&&<p>{tr(r.message)}</p>}
    {m.live&&r.state==='RUNNING'&&r.stage&&r.stage!=='Printing'&&<p>{r.stage}</p>}
    {m.live&&r.task&&!job&&<p>{tr("当前任务未关联到可核实的切片模型")}</p>}
    {!m.live&&r.state==='UNCONFIGURED'&&<a className="monitor-link" href="#/onboarding">{tr("连接打印机")} <ArrowUpRight size={16}/></a>}
    {!m.live&&r.state!=='UNCONFIGURED'&&m.row&&<button className="monitor-link" onClick={m.refresh}><WifiOff size={16}/>{tr("重新连接")}</button>}
    {!m.live&&(m.error||m.row)&&<button className="monitor-link" onClick={onDiagnose}>{tr("排查连接")}</button>}
    {m.error&&!m.row&&<button className="monitor-link" onClick={m.refresh}>{tr("重新连接")}</button>}
  </div>;
}

const emptyMachine={};
export default function PrinterHome({theme,m,count,onDiagnose}){
  const r=m.row||{}, job=m.live?r.job:null;
  const machine=r.machine||emptyMachine;
  const [view,setView]=useState('3d'),[phase,setPhase]=useState('loading');
  const [play,setPlay]=useState(()=>!window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const camera=m.live&&r.camera&&view==='camera';
  useEffect(()=>{
    const media=window.matchMedia('(prefers-reduced-motion: reduce)');
    const sync=()=>setPlay(!media.matches);
    media.addEventListener('change',sync);
    return ()=>media.removeEventListener('change',sync);
  },[]);
  const scan=view==='transparent'&&!!job;
  const alerts=(r.alerts||[]);
  const fault=alerts.some(a=>!a.notice)||['ERROR','FAILED'].includes(r.state);
  const tone=!m.live?'quiet':fault?'danger':['AWAITING_PLATE_CLEAR','PAUSE','PAUSED','PREPARE','SLICING'].includes(r.state)?'attention':'ok';
  const printing=m.live&&r.state==='RUNNING'&&!fault;
  const source=motionSource(machine,job,r.state,printing);
  const replay=source==='replay'&&phase==='ready';
  const showing=phase==='ready'||phase==='empty';
  const caption=printing&&source==='idle'?tr("运行示意 · 模拟扫掠"):source==='position'?tr("设备上报坐标"):
    replay?(job.truncated?tr("当层路径回放 · 部分轨迹"):tr("当层路径回放 · 位置示意")):
    job?(['PAUSE','PAUSED'].includes(r.state)?tr("设备暂停 · 轨迹已停止"):tr("整盘切片")):tr("机架示意");
  useEffect(()=>{
    if(!m.live||(!job&&view==='transparent')||(!r.camera&&view==='camera'))setView('3d');
  },[m.live,!!job,r.camera,view]);
  return <section className="printer-home" data-tone={tone} data-running={printing} aria-label={tr("打印监看")} data-live={m.live}>
    <div className="monitor-grid">
      <div className={'monitor-stage'+(camera?' camera-on':'')} data-transparent={scan}>
        <div className="view-bar">
          <div className="printer-name" title={r.name||r.model}><i/>{r.model||r.name||tr("打印机")}</div>
          <div className="view-choice" role="group" aria-label={tr("切换监看视图")}>
            <button aria-pressed={!camera&&!scan} onClick={()=>setView('3d')}><Box size={15}/>{tr("3D 视口")}</button>
            <button aria-pressed={scan} disabled={!job||(!camera&&phase!=='ready')}
              onClick={()=>setView(scan?'3d':'transparent')} title={tr("透明显示模型与切片内部结构")}>
              <Layers size={15}/>{tr("透视")}</button>
            {r.camera&&<button aria-pressed={!!camera} disabled={!m.live} onClick={()=>setView('camera')}
              title={tr("按需读取机内快照，设备可能按设置补光")}><Camera size={15}/>{tr("实机画面")}</button>}
          </div>

        </div>
        {alerts.length>0&&<section className="monitor-alerts" role="alert">
          {alerts.map((alert,i)=><div key={i}><CircleAlert size={15}/>{tr(alert.message)} {alert.code}</div>)}
        </section>}
        {camera?<CameraView key={r.run_id||r.task}/>:
          <Suspense fallback={<div className="cabin-message">{tr("载入视图…")}</div>}>
            <PrinterCabin key={job?.url||'empty'} job={job} state={r.state} theme={theme} machine={machine}
              printing={printing} play={play} transparent={scan} onPhase={setPhase}/>
          </Suspense>}
        <Readout m={m} onDiagnose={onDiagnose}/>
        {!camera&&showing&&<div className="cabin-caption">
          {scan&&!!job.interior?.length&&<span className="layer-key" title={tr("来自本盘切片的抽样轨迹")}>
            {job.interior.some(x=>x[6]===2)&&<span>{tr("填充")}</span>}
            {job.interior.some(x=>x[6]===3)&&<span className="support-key">{tr("支撑")}</span>}{tr("抽样")}
          </span>}
          <span className="source-note">{caption}</span>
          {printing&&<button type="button" className="replay-switch" aria-label={play?tr("暂停动画"):tr("播放动画")}
            title={play?tr("暂停动画，不影响打印"):tr("播放当层路径，不影响打印")} onClick={()=>setPlay(v=>!v)}>
            {play?<Pause size={13}/>:<Play size={13}/>}</button>}
        </div>}
      </div>
      <aside className="monitor-side">
        <Gauges m={m}/>
        <MachineInfo machine={machine} live={m.live}/>
        <Switches m={m}/>
        {!!count&&m.live&&['AWAITING_PLATE_CLEAR','IDLE','FINISH','COMPLETED'].includes(r.state)&&<a className="text-link" href="#/projects?stage=printable">{tr("可打印项目 (")}{count}) →</a>}
      </aside>
    </div>
    <Slots slots={r.slots} stale={!m.live}/>
  </section>;
}
