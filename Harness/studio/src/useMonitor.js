import {t as tr} from './i18n.js';
import {useCallback, useEffect, useRef, useState} from 'react';
import {requestJson} from './request-json';

const POLL=5000;
const identity=row=>JSON.stringify([row?.state,row?.task,row?.run_id,row?.job?.digest]);
export const isDirect=()=>window.top===window.self;

function readBack(row,command){
  const item=row.controls?.[command.target];
  return item?.state===command.action;
}

export function useMonitor(){
  const [observation,setObservation]=useState(null);
  const [error,setError]=useState(false);
  const [now,setNow]=useState(Date.now);
  const [busy,setBusy]=useState(false);
  const [feedback,setFeedback]=useState('');
  const latest=useRef(null),pending=useRef(null),alive=useRef(false),lock=useRef(false);
  const pollRef=useRef(null),clearFeedback=useRef(null);
  const refresh=useCallback(()=>pollRef.current?.(),[]);
  const say=useCallback((message,sticky=false)=>{
    clearTimeout(clearFeedback.current);
    setFeedback(message);
    if(!sticky)clearFeedback.current=setTimeout(()=>setFeedback(''),6500);
  },[]);
  const finish=useCallback(message=>{
    pending.current=null;
    lock.current=false;
    setBusy(false);say(message);
  },[say]);
  useEffect(()=>{
    let controller,timer,serial=0;
    alive.current=true;
    async function poll(){
      if(document.hidden)return;
      clearTimeout(timer);controller?.abort();
      controller=new AbortController();
      const request=++serial;
      const timeout=setTimeout(()=>controller.abort(),10500);
      try{
        const response=await fetch('/api/monitor',{signal:controller.signal,cache:'no-store',redirect:'error'});
        if(!response.ok)throw Error('monitor unavailable');
        const row=await response.json();
        if(!alive.current||request!==serial||!row?.state)return;
        const at=Date.now();
        latest.current={row,at,readonly:!isDirect()||response.headers.get('X-PrintLab-ReadOnly')==='1'||
          response.headers.get('X-StudioCockpit-ReadOnly')==='1'};
        setObservation(latest.current);setNow(at);setError(false);
        const cmd=pending.current;
        if(cmd&&row.fresh){
          if(cmd.identity!==identity(row))finish(tr("任务已变化，请核对设备。"));
          else if(readBack(row,cmd)&&row.ticket)finish(tr("设备已确认"));
        }
      }catch{
        if(alive.current&&request===serial)setError(true);
      }finally{
        clearTimeout(timeout);
        if(alive.current&&request===serial&&!document.hidden)timer=setTimeout(poll,POLL);
      }
    }
    const tick=setInterval(()=>{
      setNow(Date.now());
      if(pending.current&&Date.now()>pending.current.until)finish(tr("设备尚未确认，请核对实际状态。"));
    },1000);
    function visibility(){
      if(document.hidden){serial++;controller?.abort();clearTimeout(timer)}
      else{setNow(Date.now());poll()}
    }
    pollRef.current=poll;poll();
    document.addEventListener('visibilitychange',visibility);
    window.addEventListener('printlab:refresh',poll);
    return ()=>{
      alive.current=false;pollRef.current=null;serial++;controller?.abort();clearInterval(tick);
      clearTimeout(timer);clearTimeout(clearFeedback.current);
      document.removeEventListener('visibilitychange',visibility);
      window.removeEventListener('printlab:refresh',poll);
    };
  },[finish]);

  const row=observation?.row;
  const elapsed=observation?Math.max(0,(now-observation.at)/1000):Infinity;
  const age=row?.age==null?null:Math.max(0,row.age+elapsed);
  const reportFresh=!!row?.fresh&&age!=null&&age<=60;
  const live=reportFresh&&elapsed<14&&!error;
  const refreshDelayed=reportFresh&&!live&&!error;
  const readonly=observation?.readonly??!isDirect();
  const canControl=live&&!readonly&&!!row.ticket&&!busy;

  async function toggle(target){
    const item=row?.controls?.[target];
    if(!canControl||!item?.enabled||lock.current||document.hidden||
       latest.current!==observation||Date.now()-observation.at>14000)return;
    const action=item.state==='on'?'off':'on';
    lock.current=true;setBusy(true);say(tr("正在提交…"),true);
    const controller=new AbortController();
    const timer=setTimeout(()=>controller.abort(),14500);
    try{
      const options={redirect:'error',signal:controller.signal};
      const session=await requestJson('/api/prepared/session',options);
      if(!alive.current||document.hidden||identity(latest.current?.row)!==identity(row)){
        if(alive.current)finish(tr("页面或任务已变化，未发送。"));
        return;
      }
      const ack=await requestJson('/api/monitor/control',{...options,method:'POST',
        headers:{'Content-Type':'application/json','X-PrintLab-CSRF':session.csrf_token},
        body:JSON.stringify({target,action,ticket:row.ticket})});
      if(!alive.current)return;
      if(!ack.accepted)throw Error(tr("请核对实际状态"));
      pending.current={identity:identity(row),target,action,until:Date.now()+14000};
      say(tr("等待设备回读…"),true);
    }catch(e){
      if(alive.current)finish(/[\u4e00-\u9fa5]/.test(e.message)?e.message:tr("结果未知，请核对设备。不会自动重试。"));
    }finally{
      clearTimeout(timer);refresh();
    }
  }
  return {row,now,at:observation?.at,live,refreshDelayed,age,readonly,error,canControl,busy,toggle,feedback,refresh};
}

export function useCamera(){
  const [frame,setFrame]=useState(null);
  const [unavailable,setUnavailable]=useState(false);
  useEffect(()=>{
    let controller,timer,active=true,seq=0,url;
    function clear(){
      if(url)URL.revokeObjectURL(url);
      url=null;setFrame(null);
    }
    async function load(){
      if(!active||document.hidden)return;
      const id=++seq;
      controller=new AbortController();
      const timeout=setTimeout(()=>controller.abort(),8000);
      try{
        const r=await fetch('/api/monitor/camera',{signal:controller.signal,cache:'no-store',redirect:'error'});
        if(!r.ok||r.headers.get('Content-Type')!=='image/jpeg')throw Error('no frame');
        const blob=await r.blob();
        if(!active||id!==seq)return;
        const old=url;
        url=URL.createObjectURL(blob);
        const image=new Image();image.src=url;
        try{await image.decode()}
        finally{if(old)URL.revokeObjectURL(old)}
        if(active&&id===seq){setFrame(url);setUnavailable(false)}
      }catch{
        if(active&&id===seq){clear();setUnavailable(true)}
      }finally{
        clearTimeout(timeout);
        if(active&&id===seq&&!document.hidden)timer=setTimeout(load,POLL);
      }
    }
    function visibility(){
      seq++;controller?.abort();clearTimeout(timer);clear();
      if(!document.hidden)load();
    }
    load();document.addEventListener('visibilitychange',visibility);
    return ()=>{
      active=false;seq++;controller?.abort();clearTimeout(timer);
      if(url)URL.revokeObjectURL(url);
      document.removeEventListener('visibilitychange',visibility);
    };
  },[]);
  return {frame,unavailable};
}
