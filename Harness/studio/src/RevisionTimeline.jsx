import {t as tr, getLanguage} from './i18n.js';
import {StarButton} from './StudioViews';
import React, {useEffect, useRef, useState} from 'react';
import {ArrowLeft, ArrowRight, Box, Check, Printer} from 'lucide-react';
import {requestJson} from './request-json';
import {requestId} from './IdeaModal';
import './revision-timeline.css';

function dateLabel(value) {
  if (!value) return tr("时间未知");
  return new Date(value).toLocaleString(getLanguage(), {
    year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hour12:false
  });
}

function Thumbnail({row}) {
  const [failed, setFailed] = useState(false);
  return <span className="revision-picture">
    {row.cover_url && !failed ?
      <img src={row.cover_url} loading="lazy" alt={row.revision+(" " + tr("模型渲染"))} onError={()=>setFailed(true)}/> :
      <span className="revision-missing"><Box size={22}/>{tr("预览待补")}</span>}
    <span className="revision-number">{row.revision}</span>
    {row.is_current && <span className="revision-current">{tr("当前")}</span>}
  </span>;
}

export function RevisionTimeline({rows, selected, projectId, statusName}) {
  const rail = useRef(null);
  const [edges, setEdges] = useState([true, true]);
  useEffect(() => {
    const el = rail.current;
    if (!el) return;
    const sync = () => setEdges([el.scrollLeft < 2, el.scrollWidth - el.clientWidth - el.scrollLeft < 2]);
    function reveal() {
      const active = el.querySelector('[aria-current="true"]');
      if (active) {
        const start = active.parentElement.offsetLeft;
        if (start < el.scrollLeft || start + active.offsetWidth > el.scrollLeft + el.clientWidth) {
          el.scrollLeft = start - (el.clientWidth - active.offsetWidth)/2;
        }
      }
      sync();
    }
    const observer = new ResizeObserver(reveal);
    observer.observe(el);
    el.addEventListener('scroll', sync, {passive:true});
    reveal();
    return () => {observer.disconnect(); el.removeEventListener('scroll', sync)};
  }, [selected, rows.length]);
  if (!rows.length) return null;
  function scroll(direction) {
    const el = rail.current;
    el.scrollBy({left:direction * el.clientWidth * .8, behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
  }
  return <section className="revision-history" aria-label={tr("项目内的模型")}>
    <div className="revision-title">
      <h2>{tr("项目内的模型")} <small>{tr("（{0} 个版本）", rows.length)}</small></h2>
      <span>{tr("选择版本仅预览")}</span>
      {!(edges[0] && edges[1]) && <div className="revision-paging">
        <button className="icon-button" disabled={edges[0]} onClick={()=>scroll(-1)} aria-label={tr("查看更早版本")}><ArrowLeft size={16}/></button>
        <button className="icon-button" disabled={edges[1]} onClick={()=>scroll(1)} aria-label={tr("查看更新版本")}><ArrowRight size={16}/></button>
      </div>}
    </div>
    <ol className="revision-rail" ref={rail}>
      {rows.map(row=><li key={row.revision}>
        <a className="revision-item" href={`#/projects/${projectId}/${row.revision}`}
          aria-current={selected===row.revision?'true':undefined}>
          <Thumbnail key={row.cover_url} row={row}/>
          <span className="revision-caption">
            <strong title={tr(row.summary)}>{row.color_name || tr(row.summary)}</strong>
            <span className="revision-state">
              {row.status==='accepted' && <Check size={14}/>}
              {row.reference_only?tr("参考配色"):statusName(row.status)}
              {row.source_revision && <span>{tr("源自")} {row.source_revision}</span>}
            </span>
            <time dateTime={row.built_at||undefined}>{dateLabel(row.built_at)}</time>
          </span>
        </a>
      <StarButton kind="revision" entity={projectId+':'+row.revision}/> </li>)}
    </ol>
  </section>;
}

export function PartMaterials({row}) {
  if (!row?.parts?.length) return null;
  return <section className="revision-parts" aria-label={tr("本版设计用料")}>
    <h3>{row.color_name}</h3>
    {row.parts.map(({id, name, swatch:s})=><div key={id} className="revision-material">
      <span style={{backgroundColor:s.hex}} aria-hidden="true"/>
      <div><strong>{name}</strong><span>{s.name}</span>
        <small>{s.source==='stock' ? [s.material, s.series, s.number, (tr("卷") + " ")+s.spool_id].filter(Boolean).join(' · ') : tr("参考色 · 库存未知")}</small>
      </div>
    </div>)}
    <p>{row.reference_only?tr("参考色未绑定库存，需按可用耗材重新生成。"):tr("设计时的库存记录，打印前重新核对装料。")}</p>
  </section>;
}

export function PrepareRevision({project, row, onPrepared}) {
  const dialog = useRef(null), pending = useRef(null), sending = useRef(false);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  function open() {
    setError('');
    try {
      pending.current ||= {request_id:requestId(), expected_current:project.current_revision,
        expected_job_id:project.current_attempt?.id??null, build_sha256:row.build_sha256};
      dialog.current.showModal();
    } catch (e) { setError(e.message) }
  }
  async function prepare() {
    if (sending.current) return;
    sending.current = true; setBusy(true); setError('');
    try {
      const session = await requestJson('/api/prepared/session');
      const result = await requestJson(`/api/projects/${project.id}/revisions/${row.revision}/prepare`, {
        method:'POST', headers:{'Content-Type':'application/json', 'X-PrintLab-CSRF':session.csrf_token},
        body:JSON.stringify(pending.current)
      });
      dialog.current.close();
      onPrepared(result);
    } catch (e) {
      setError(e instanceof TypeError?tr("连接中断。可用同一编号重试，也可刷新查看版本记录。"):e.message);
    } finally { sending.current=false; setBusy(false) }
  }
  if (row.is_current || row.reference_only) return null;
  if (!row.can_prepare) return <p className="revision-help">{tr("本版缺少完整的模型或校验记录，暂不能准备打印。")}</p>;
  if (window.top!==window.self) return <a href={location.href} target="_blank" rel="noopener noreferrer" className="text-link">{tr("独立打开以准备打印")}</a>;
  return <div className="revision-prepare">
    <button className="button primary full" onClick={open}><Printer size={17}/>{tr("用 {0} 准备打印",row.revision)}</button>
    {error && !pending.current && <p role="alert">{error}</p>}
    <dialog ref={dialog} aria-labelledby="prepare-title" className="modal revision-dialog"
      onCancel={e=>{if (sending.current) e.preventDefault()}}>
      <h2 id="prepare-title">{tr("从 {0} 准备打印？",row.revision)}</h2>
      <p><strong>{project.name} · {row.color_name || tr(row.summary)}</strong></p>
      <p>{tr("将基于此版创建新的当前版本和待切片任务。原版和已有任务保留。新任务需要单独批准。")}</p>
      <p>{tr("这一步不会发送打印。切片后还需核对用料、设备、预览和文件，再单独确认打印与清板。")}</p>
      {error && <p className="attempt-warning" role="alert">{error}</p>}
      <div>
        <button className="button secondary" autoFocus disabled={busy} onClick={()=>dialog.current.close()}>{tr("取消")}</button>
        <button className="button primary" disabled={busy} onClick={prepare}>{busy?tr("准备中…"):tr("创建版本和任务")}</button>
      </div>
    </dialog>
  </div>;
}
