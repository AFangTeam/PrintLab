import {t as tr, nozzleRoute, getLanguage} from './i18n.js';
import React,{useEffect,useState} from 'react';
import {Clock3,CheckCircle2,AlertCircle,Printer} from 'lucide-react';
import {estimateDuration,estimateWeight} from './presentation';
import './print-status.css';

const phase={get dispatching() { return tr("正在下发"); },get submitted() { return tr("已接受 · 等待设备确认"); },get preparing() { return tr("准备 / 加热中"); },get running() { return tr("运行中 · 首层未核实"); },get printing() { return tr("设备报告打印进度"); },get paused() { return tr("已暂停"); },get awaiting_physical_review() { return tr("设备完成 · 待实物验收"); },get failed() { return tr("本次任务失败"); },get cancelled() { return tr("本次任务取消"); },get dispatch_unknown() { return tr("执行结果待核对"); },get awaiting_approval() { return tr("待确认打印"); },get approved() { return tr("已确认 · 尚未下发"); },get awaiting_configuration() { return tr("试切片 · 待配置"); }};
const date=t=>t?new Date(t).toLocaleString(getLanguage(),{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'}):tr("尚无记录");

export function CurrentAttempt({record:r,physicalReview}){
 if(!r)return null;
 const observation=r.reconciliation,uncertain=r.receipt_unresolved||(observation&&observation.state!=='current'),p=r.printer_progress;
 return <section className="current-attempt" aria-label={tr("当前打印任务")}><div className="attempt-title"><Printer size={22}/><div><span className="section-eyebrow">{tr("当前打印尝试")}</span><h2>{physicalReview?.outcome==='passed'?tr("设备完成 · 实物已验收"):uncertain?tr("状态待核对"):phase[r.state]||r.state}</h2></div></div><p>{r.execution_phase||(r.trial_only?tr("配置核对完成后再确认打印。"):tr("与下方历史任务分开记录。"))}</p>{p&&<p>{tr("设备进度")} {p.progress??tr("未知")}{tr("% · 层数")} {p.layer_num??tr("未知")} / {p.total_layers??tr("未知")}</p>}{uncertain&&<p className="attempt-warning">{observation?.message||tr("当前显示上次状态；没有重发任务。")}</p>}<div className="attempt-meta"><span>{r.id}</span><span>{r.mapping?.transport==='bambu_native'?tr("原生通道 · 内部存储"):tr("打印管理队列")}</span><span>{tr("更新")} {date(r.last_reconciled_at||r.updated_at||r.created_at)}</span></div></section>
}

export function ConfirmationCard({projectId,revision,jobId}){
 const [card,setCard]=useState(null),[error,setError]=useState('');
 useEffect(()=>{let alive=true;const load=()=>fetch(`/api/projects/${encodeURIComponent(projectId)}/confirmation?job=${encodeURIComponent(jobId)}`,{cache:'no-store'}).then(r=>{if(!r.ok)throw Error(tr("确认信息暂时无法读取"));return r.json()}).then(c=>{if(alive){setCard(c);setError('')}}).catch(e=>alive&&setError(e.message));load();addEventListener('printlab:refresh',load);return()=>{alive=false;removeEventListener('printlab:refresh',load)}},[projectId,revision,jobId]);
 if(error)return <p className="attempt-warning" role="alert">{error}{tr("，刷新后重试。")}</p>;if(!card)return null;
 if(card.job_id!==jobId||card.revision!==revision||card.project_id!==projectId)
   return <p className="attempt-warning" role="alert">{tr("确认记录与本版不一致，请刷新后再核对。")}</p>;
 const rows=[[tr("模型"),`${card.project_name} · ${card.revision||tr("版本待确认")}`],[tr("打印板"),card.plate_type||tr("板型待核实")],[tr("预计耗时"),estimateDuration(card.estimates?.prediction_seconds)||tr("尚未估算")],[tr("预计用料"),estimateWeight(card.estimates?.weight_grams)||tr("尚未估算")]];
 const facts=card.facts||{},names={design_selected:tr("造型已选定"),colors_selected:tr("配色已确认"),material_loaded:tr("装料已确认"),plate_clear:tr("本次打印板已清空"),print_authorized:tr("具体任务已获授权")};
 return <section className="confirmation-card" aria-label={tr("打印确认卡")}><div className="section-heading"><div><span className="eyebrow">{card.already_dispatched?'TASK RECORD':'READY TO REVIEW'}</span><h2>{card.already_dispatched?tr("这次任务的确认记录"):tr("打印确认卡")}</h2></div></div><dl className="confirmation-specs">{rows.map(([key,value])=><div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
 {card.routes?.length>0&&<div className="confirmation-routes">{card.routes.map((r,i)=><div key={i}><strong>AMS {String.fromCharCode(65+(r.ams_id||0))} {tr("· 槽")} {r.slot_number}</strong><span>{r.english_label||r.material||'Material not identified'}{r.material_number?` (${r.material_number})`:''}</span><span>{(r.route_text && nozzleRoute({...r,text:r.route_text}))||(r.physical_extruder==null?tr("喷嘴路线待核实"):tr("→ 喷嘴 {0}", r.physical_extruder+1))}</span></div>)}</div>}
 <div className="confirmation-facts">{Object.entries(facts).map(([key,f])=><p key={key}>{f.value?<CheckCircle2 size={16}/>:<AlertCircle size={16}/>}<span>{names[key]||key}{!f.value?(" " + tr("· 已撤回")):!card.already_dispatched&&f.fresh===false?(" " + tr("· 已过期，需更新")):''}<small>{date(f.recorded_at)}</small></span></p>)}</div>
 {(card.validation_alerts||[]).map((a,i)=><p className="attempt-warning" key={i}><AlertCircle size={18}/><span>{tr(a.message)}</span></p>)}
 {card.already_dispatched?<p className="confirmation-caption">{tr("这次任务已经下发，保留提交时的确认；这里不会重复发送。")}</p>:card.missing?.length>0?<div className="confirmation-missing"><h3>{tr("还缺这些信息")}</h3><ul>{card.missing.map((m,i)=><li key={i}>{tr(m.label)}{m.needs_user?'':(" " + tr("· 由工作流核查"))}</li>)}</ul></div>:<p className="confirmation-caption">{tr("已记录的回答会沿用；下发前仍需核对实时设备及准确文件。")}</p>}
 <p className="confirmation-caption"><Clock3 size={15}/>{tr("读取")} {date(card.observed_at)} {tr("· 耗时与用料是切片估算。板型长期保存，本次清板另行记录。")}</p></section>
}
