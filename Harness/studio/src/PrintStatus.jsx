import {diagnostic, getLanguage, t} from './i18n';
import React,{useEffect,useState} from 'react';
import {Clock3,CheckCircle2,AlertCircle,Printer} from 'lucide-react';
import {estimateDuration,estimateWeight} from './presentation';
import './print-status.css';

const phase={dispatching:'Sending',submitted:'Accepted · Awaiting printer confirmation',preparing:'Preparing / Heating',running:'Running · First layer unverified',printing:'Printer reports progress',paused:'Paused',awaiting_physical_review:'Printer finished · Awaiting physical acceptance',failed:'Print attempt failed',cancelled:'Print attempt cancelled',dispatch_unknown:'Verify send result',awaiting_approval:'Awaiting print approval',approved:'Approved · Awaiting submission',awaiting_configuration:'Trial slice · Setup needed'};
const date=value=>value?new Date(value).toLocaleString(getLanguage(),{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'}):t("No record yet");

export function CurrentAttempt({record:r}){
 if(!r)return null;
 const observation=r.reconciliation,uncertain=observation&&observation.state!=='current',p=r.printer_progress;
 return <section className="current-attempt" aria-label={t("Current print job")}><div className="attempt-title"><Printer size={22}/><div><span className="section-eyebrow">{t("Current Print Attempt")}</span><h2>{uncertain?t("Verify status"):t(phase[r.state]||r.state)}</h2></div></div><p>{diagnostic(r.execution_phase)||(r.trial_only?t("Verify the setup before approving this print."):t("See Slices & Prints for previous attempts."))}</p>{p&&<p>{t("Printer progress ")}{p.progress??t("Unknown")}{t("% · Layer ")}{p.layer_num??t("Unknown")} / {p.total_layers??t("Unknown")}</p>}{uncertain&&<p className="attempt-warning">{diagnostic(observation.message)||t("Showing the last known status. Verify the printer before retrying.")}</p>}<div className="attempt-meta"><span>{r.id}</span><span>{r.mapping?.transport==='bambu_native'?t("Native route · Internal storage"):t("Print manager queue")}</span><span>{t("Updated ")}{date(r.last_reconciled_at||r.updated_at||r.created_at)}</span></div></section>
}

export function ConfirmationCard({projectId}){
 const [card,setCard]=useState(null),[error,setError]=useState('');
 useEffect(()=>{let alive=true;const load=()=>fetch(`/api/projects/${encodeURIComponent(projectId)}/confirmation`,{cache:'no-store'}).then(r=>{if(!r.ok)throw Error(t("Print confirmation is currently unavailable"));return r.json()}).then(c=>{if(alive){setCard(c);setError('')}}).catch(e=>alive&&setError(e.message));load();addEventListener('printlab:refresh',load);return()=>{alive=false;removeEventListener('printlab:refresh',load)}},[projectId]);
 if(error)return <p className="attempt-warning" role="alert">{error}{t(". Refresh to try again.")}</p>;if(!card)return null;
 const rows=[[t("Model"),`${card.project_name} · ${card.revision||t("Revision unconfirmed")}`],[t("Build plate"),card.plate_type||t("Plate type unverified")],[t("Estimated time"),estimateDuration(card.estimates?.prediction_seconds)||t("Estimate pending")],[t("Estimated filament"),estimateWeight(card.estimates?.weight_grams)||t("Estimate pending")]];
 const facts=card.facts||{},names={design_selected:t("Shape selected"),colors_selected:t("Colors confirmed"),material_loaded:t("Loaded filament confirmed"),plate_clear:t("Plate cleared for this print"),print_authorized:t("This job has been authorized")};
 return <section className="confirmation-card" aria-label={t("Print Confirmation")}><div className="section-heading"><div><span className="eyebrow">{card.already_dispatched?'TASK RECORD':'READY TO REVIEW'}</span><h2>{card.already_dispatched?t("Print Confirmation Record"):t("Print Confirmation")}</h2></div></div><dl className="confirmation-specs">{rows.map(([key,value])=><div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
 {card.routes?.length>0&&<div className="confirmation-routes">{card.routes.map((r,i)=><div key={i}><strong>AMS {String.fromCharCode(65+(r.ams_id||0))}{t(" · Slot ")}{r.slot_number}</strong><span>{r.english_label||r.material||'Material not identified'}{r.material_number?` (${r.material_number})`:''}</span><span>{diagnostic(r.route_text)||(r.physical_extruder==null?t("Nozzle mapping unverified"):t("→ Nozzle {0}", r.physical_extruder+1))}</span></div>)}</div>}
 <div className="confirmation-facts">{Object.entries(facts).map(([key,f])=><p key={key}>{f.value?<CheckCircle2 size={16}/>:<AlertCircle size={16}/>}<span>{names[key]||key}{!f.value?t(" · Revoked"):!card.already_dispatched&&f.fresh===false?t(" · Expired"):''}<small>{date(f.recorded_at)}</small></span></p>)}</div>
 {(card.validation_alerts||[]).map((a,i)=><p className="attempt-warning" key={i}><AlertCircle size={18}/><span>{a.message}</span></p>)}
 {card.already_dispatched?<p className="confirmation-caption">{t("This record preserves the confirmations from when the job was sent.")}</p>:card.missing?.length>0?<div className="confirmation-missing"><h3>{t("Checks Still Needed")}</h3><ul>{card.missing.map((m,i)=><li key={i}>{diagnostic(m.label)}{m.needs_user?'':t(" · Workflow check")}</li>)}</ul></div>:<p className="confirmation-caption">{t("Saved confirmations carry over. Verify the live printer state and exact file before sending.")}</p>}
 <p className="confirmation-caption"><Clock3 size={15}/>{t("Read ")}{date(card.observed_at)}{t(" · Time and filament are slicer estimates. Plate type is retained across jobs. Confirm a clear plate for each print.")}</p></section>
}
