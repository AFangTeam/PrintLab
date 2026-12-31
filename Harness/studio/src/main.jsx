import {About, Connection, useSettingsInfo} from './SettingsInfo.jsx';
import {t as tr, applyWorkspaceDefaultLanguage, getLanguage, useLanguage, setLanguage} from './i18n.js';
import React, { useState, useEffect, useRef, lazy, Suspense } from 'react';
import { createRoot } from 'react-dom/client';
import ReactMarkdown from 'react-markdown';
import {
  Palette,
  ArrowUpRight,
  ArrowLeft,
  Grid2X2,
  BookOpen,
  Printer,
  History as HistoryIcon,
  Star,
  Plus,
  Sun,
  Moon,
  Search,
  Box,
  Download,
  FileText,
  X,
  Clock3,
  RefreshCw,
  WifiOff,
  Settings2,
  AlertCircle,
  FolderOpen,
  Package,
  ShoppingBag,
} from 'lucide-react';
const ColorStudio = lazy(() => import('./ColorStudio'));
const ModelViewer = lazy(() => import('./ModelViewer'));
import './styles.css';
import Shop from './Shop';
import PrinterHome, { labelFor } from './PrinterHome';
import { RevisionTimeline, PartMaterials, PrepareRevision } from './RevisionTimeline';
import History from './History';
import { useMonitor } from './useMonitor';
import { PreparedCard, SenderSetup } from './Prepared';
import DeleteProject from './DeleteProject';
import IdeaModal, { pendingIdea } from './IdeaModal';
import { TagEditor, Stock, Projects, StarButton, Plates, Catalogue, VersionPrints } from './StudioViews';
import Onboarding from './Onboarding';
import { needsStudioSenderSetup } from './preparedRouting';
import { CurrentAttempt, ConfirmationCard } from './PrintStatus';
import {
  trustedBambuddyOrigin,
  estimateDuration,
  estimateWeight,
  materialDisplayColor,
} from './presentation';

const labels = {
  get approval_stale() { return tr("原批准已失效"); },
  get awaiting_slice() { return tr("待切片"); },
  get accepted() { return tr("实物已验收"); },
  get missing_preview() { return tr("预览待补"); },
  get unverified() { return tr("待核验"); },
  get unknown() { return tr("未知"); },
  get slicing() { return tr("切片中"); },
  get slice_failed() { return tr("切片失败"); },
  get designing() { return tr("设计中"); },
  get draft() { return tr("构思中"); },
  get built() { return tr("模型已生成"); },
  get validated() { return tr("模型已检查"); },
  get awaiting_review() { return tr("待确认"); },
  get awaiting_approval() { return tr("待打印确认"); },
  get awaiting_configuration() { return tr("试切片 · 待配置"); },
  get sliced() { return tr("已切片"); },
  get approved() { return tr("已批准"); },
  get submitted() { return tr("已接受"); },
  get dispatching() { return tr("正在下发"); },
  get dispatch_unknown() { return tr("执行结果待核对"); },
  get preparing() { return tr("准备 / 加热中"); },
  get running() { return tr("运行中 · 首层未核实"); },
  get paused() { return tr("已暂停"); },
  get printing() { return tr("打印中"); },
  get awaiting_inspection() { return tr("待实物检查"); },
  get awaiting_physical_review() { return tr("待实物验收"); },
  get needs_changes() { return tr("需处理"); },
  get cancelled() { return tr("已取消"); },
  get completed() { return tr("已完成"); },
  get failed() { return tr("需处理"); },
  get archived() { return tr("已归档"); },
  get ready() { return tr("准备就绪"); },
};
const kinds = { get functional() { return tr("实用品"); }, get sculpture() { return tr("造型"); } };
import './studio.css';
const tabs = [
  { id: 'printer', get name() { return tr("打印机"); }, icon: Box },
  { id: 'models', get name() { return tr("模型"); }, icon: HistoryIcon },
  { id: 'projects', get name() { return tr("项目"); }, icon: Grid2X2 },
  { id: 'favorites', get name() { return tr("收藏"); }, icon: Star },
  { id: 'materials', get name() { return tr("耗材"); }, icon: Package },
];
const categoryNames = {
  get Context() { return tr("共同约定"); },
  get Devices() { return tr("设备资料"); },
  get Materials() { return tr("材料知识"); },
  get References() { return tr("设计参考"); },
  get Research() { return tr("调研档案"); },
  get Library() { return tr("资料库"); },
  get context() { return tr("共同约定"); },
  get device() { return tr("设备资料"); },
  get materials() { return tr("材料知识"); },
  get research() { return tr("调研档案"); },
  get references() { return tr("设计参考"); },
};
const date = (t) =>
  t && !Number.isNaN(+new Date(t))
    ? new Intl.DateTimeFormat(getLanguage(), { month: 'short', day: 'numeric' }).format(new Date(t))
    : tr("尚无记录");
const time = (t) => {
  if (!t) return tr("尚未同步");
  const d = new Date(t);
  return Number.isNaN(+d)
    ? tr("时间未知")
    : d.toLocaleString(getLanguage(), { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
};
const sizeText = (n) =>
  !n ? '—' : n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;
const asArray = (v) => (Array.isArray(v) ? v : []);
async function request(path) {
  const r = await fetch(path, { cache: 'no-store' });
  if (!r.ok) throw new Error(r.status === 404 ? tr("没有找到这份资料") : tr("服务返回 {0}", r.status));
  return r.json();
}
function statusName(s) {
  return labels[s] || s || tr("待整理");
}
function statusClass(s) {
  return ['completed', 'validated', 'ready'].includes(s)
    ? 'positive'
    : ['failed', 'offline'].includes(s)
      ? 'attention'
      : ['printing', 'preparing', 'running', 'paused', 'approved'].includes(s)
        ? 'accent'
        : '';
}
function Status({ value }) {
  return (
    <span className={`status ${statusClass(value)}`}>
      <span />
      {statusName(value)}
    </span>
  );
}
function Logo() {
  return (
    <svg width="31" height="34" viewBox="0 0 31 34" fill="none" aria-hidden="true">
      <path d="M15.5 2 28 9.3v15.4L15.5 32 3 24.7V9.3L15.5 2Z" stroke="currentColor" strokeWidth="1.7" />
      <path
        d="m3 9.3 12.5 7.3L28 9.3M15.5 16.6V32M9.3 5.6l12.5 7.3v8.7"
        stroke="currentColor"
        strokeWidth="1.7"
      />
    </svg>
  );
}
function Empty({ icon: Icon = Box, title, description, children }) {
  return (
    <div className="empty-state">
      <Icon size={32} strokeWidth={1.3} />
      <h3>{title}</h3>
      <p>{description}</p>
      {children}
    </div>
  );
}
function Loading() {
  return (
    <div className="loading-layout" aria-label={tr("正在加载")}>
      <div className="skeleton skeleton-title" />
      <div className="skeleton skeleton-line" />
      <div className="skeleton skeleton-hero" />
    </div>
  );
}
function nativeUrl(base, path = '') {
  try {
    const u = new URL(base || 'http://127.0.0.1:8017');
    if (
      ['localhost', '127.0.0.1'].includes(u.hostname) &&
      !['localhost', '127.0.0.1'].includes(location.hostname)
    )
      u.hostname = location.hostname;
    u.pathname = path;
    return u.href;
  } catch {
    return '#';
  }
}
function useHash(setSettings) {
  function read() {
    const [path, query] = location.hash.slice(2).split('?'),
      params = new URLSearchParams(query);
    const [base, id] = path.split('/');
    let route =
      path ||
      (/^P[0-9]{3,}$/.test(new URLSearchParams(location.search).get('project'))
        ? 'projects/' + new URLSearchParams(location.search).get('project')
        : 'printer');
    const legacy = {
      workspace: 'works',
      prepared: 'works',
      favorites: 'works',
      overview: 'printer',
      history: 'printer',
      device: 'materials',
      shop: 'materials',
      onboarding: 'works',
      library: 'works',
    };
    if (Object.hasOwn(legacy, base)) route = legacy[base];
    if (base === 'projects' && !id) route = 'works';
    if (route === 'works') {
      const stage = params.get('stage');
      params.delete('stage');
      if (base === 'prepared' || stage === 'printable') {
        const project = params.get('project');
        params.delete('project');
        params.set('tab', 'projects');
        params.set('ready', '1');
        if (project) params.set('project', project);
      } else if (base === 'favorites' || stage === 'favorites') params.set('tab', 'favorites');
      else if (stage === 'printed') params.set('tab', 'models');
      else if (stage === 'archived') params.set('archive', '1');
    }
    if (route === 'works') {
      route = ['models', 'favorites'].includes(params.get('tab')) ? params.get('tab') : 'projects';
      params.delete('tab');
    }
    if (base === 'history') params.set('view', 'history');
    if (base === 'shop') {
      params.set('tab', 'shop');
      if (id) params.set('project', id);
    }
    if (['onboarding', 'library'].includes(base)) setSettings(base);
    const hash = route + (params.size ? '?' + params : '');
    if (location.hash !== '#/' + hash) history.replaceState(null, '', '#/' + hash);
    return hash;
  }
  const [hash, setHash] = useState(read);
  useEffect(() => {
    const change = () => {
      setSettings('');
      setHash(read());
      window.scrollTo(0, 0);
    };
    addEventListener('hashchange', change);
    return () => removeEventListener('hashchange', change);
  }, []);
  return [hash, (next) => (location.hash = '/' + next)];
}

function Modal({ title, onClose, children, wide = false, nested = false }) {
  const ref = useRef(null);
  useEffect(() => {
    if (nested) return;
    const previous = document.activeElement;
    const onKey = (e) => {
      if (e.key === 'Escape') onClose();
      if (e.key === 'Tab') {
        const elements = [...ref.current.querySelectorAll('button,input,textarea,a[href],select')].filter(
          (x) => !x.disabled,
        );
        const first = elements[0],
          last = elements.at(-1);
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last?.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first?.focus();
        }
      }
    };
    document.addEventListener('keydown', onKey);
    document.body.style.overflow = 'hidden';
    ref.current?.querySelector('button')?.focus();
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = '';
      previous?.focus();
    };
  }, [nested]);
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <section
        className={`modal ${wide ? 'modal-wide' : ''}`}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        ref={ref}
      >
        <div className="modal-heading">
          <h2>{title}</h2>
          <button className="icon-button" aria-label={tr("关闭")} onClick={onClose}>
            <X size={20} />
          </button>
        </div>
        {children}
      </section>
    </div>
  );
}
function DocumentModal({ document: doc, onClose }) {
  const [text, setText] = useState(null),
    [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    fetch(doc.url, { signal: controller.signal })
      .then((r) => {
        if (!r.ok) throw Error(tr("无法读取资料（{0}）", r.status));
        return r.text();
      })
      .then(setText)
      .catch((e) => {
        if (e.name !== 'AbortError') setError(e.message);
      });
    return () => controller.abort();
  }, [doc.url]);
  return (
    <Modal title={doc.title || doc.name} onClose={onClose} wide>
      <div className="document-meta">
        <span>{doc.path}</span>
        <a href={doc.url} download className="text-link">
          <Download size={16} />
          {tr("下载原文")}
        </a>
      </div>
      {error ? (
        <div className="inline-error">{error}</div>
      ) : text === null ? (
        <p className="muted">{tr("正在读取…")}</p>
      ) : (
        <div className="markdown">
          {/\.md$/i.test(doc.path || '') ? (
            <ReactMarkdown>{text}</ReactMarkdown>
          ) : (
            <pre className="source-text">{text}</pre>
          )}
        </div>
      )}
    </Modal>
  );
}
function Cover({ project: p }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [p.cover_url]);
  return p.cover_url && !failed ? (
    <img src={p.cover_url} onError={() => setFailed(true)} alt={tr("{0} 模型预览", p.name)} loading="lazy" />
  ) : (
    <div className="cover-empty">
      <Box size={44} strokeWidth={1} />
      <span>{tr("预览待生成")}</span>
    </div>
  );
}
function DimensionStrip({ dimensions }) {
  let d = dimensions;
  if (d && !Array.isArray(d)) d = [d.x ?? d.width, d.y ?? d.depth, d.z ?? d.height];
  return (
    <div className="dimensions-strip">
      {[tr("宽"), tr("深"), tr("高")].map((label, i) => (
        <div key={label}>
          <span>{label}</span>
          <strong>
            {Number.isFinite(+d?.[i]) && d?.[i] != null ? Number(d[i]).toFixed(1) : '—'}
            <small>mm</small>
          </strong>
        </div>
      ))}
    </div>
  );
}
function ProjectDetail({ id, requestedRevision, onNavigate, onDeleted, groups, open, refresh, summary }) {
  const [project, setProject] = useState(null),
    [error, setError] = useState(''),
    [tab, setTab] = useState('brief');
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let alive = true,
      latest = 0;
    async function load() {
      const sequence = ++latest;
      try {
        const data = await request('/api/projects/' + encodeURIComponent(id));
        if (alive && sequence === latest) {
          setProject(data);
          setError('');
        }
      } catch (e) {
        if (alive && sequence === latest) setError(e.message);
      }
    }
    load();
    addEventListener('printlab:refresh', load);
    return () => {
      alive = false;
      removeEventListener('printlab:refresh', load);
    };
  }, [id, reload]);
  if (error)
    return (
      <Empty icon={AlertCircle} title={tr("项目暂时无法打开")} description={error}>
        <button className="button secondary" onClick={() => onNavigate('projects')}>
          {tr("返回图册")}
        </button>
      </Empty>
    );
  if (!project) return <Loading />;
  const p = project,
    rows = asArray(p.timeline);
  const row =
    rows.find((r) => r.revision === (requestedRevision || p.current_revision)) ||
    (!requestedRevision ? rows.at(-1) : null);
  if (requestedRevision && !row)
    return (
      <Empty title={tr("这个版本暂时无法打开")} description={tr("没有找到对应的版本记录。")}>
        <a className="text-link" href={'#/projects/' + id}>
          {tr("返回项目")}
        </a>
      </Empty>
    );
  const revision = row?.revision,
    current = !!row?.is_current,
    model = row?.model_url,
    cover = row?.cover_url;
  const prints = asArray(p.prints).filter(
    (r) => r.revision === revision && r.project_id === p.id && row?.job_ids.includes(r.id),
  );
  const job = prints.find((r) => r.id === row?.attempt_id);
  const active = current && job && job.id === p.current_attempt?.id;
  const material = job?.mapping?.material || asArray(job?.sliced_filament_types).join(' / ') || tr("未知");
  const accepted =
    { passed: tr("已通过"), failed: tr("未通过"), needs_changes: tr("需改进") }[row?.physical_review?.outcome] || tr("未知");
  const downloadable = asArray(p.files).filter((file) => {
    const [category, version] = file.path.split('/');
    if (file.path.endsWith('.lock')) return false;
    if (category === 'Print') return row?.job_ids.includes(version);
    if (category === 'Sources') return current || !row;
    return ['Design', 'Exports', 'Preview'].includes(category) && version === revision;
  });
  const history = asArray(row?.reviews).map((r) => ({
    ...r,
    type: (tr("实物复盘 ·") + " ") + revision,
    name: r.job_id,
  }));
  if (current || !row) {
    const bound = new Set(rows.flatMap((r) => r.reviews.map((review) => review.note_path)));
    history.push(
      ...asArray(p.reviews)
        .filter((r) => !bound.has('Review/' + r.name))
        .map((r) => ({ ...r, type: tr("项目资料 · 未绑定本版") })),
      ...asArray(p.sessions).map((r) => ({ ...r, type: tr("项目交接") })),
    );
  }
  const tabs = [
    ['brief', tr("需求与复盘")],
    ['files', tr("版本文件")],
    ['prints', tr("切片与打印记录")],
  ];
  function prepared(result) {
    setProject(null);
    setReload((v) => v + 1);
    setTab('prints');
    location.hash = '/projects/' + p.id + '/' + result.revision;
    window.dispatchEvent(new Event('printlab:refresh'));
  }
  return (
    <div className="timeline-detail">
      <button className="breadcrumb" onClick={() => onNavigate('projects')}>
        <ArrowLeft size={16} />
        {tr("项目")}<span>/</span>
        {p.id}
      </button>
      <header className="page-heading detail-heading">
        <div>
          <h1>{p.name}</h1>
          {p.summary && <p>{p.summary}</p>}
          <TagEditor kind="project" entity={p.id} tags={p.tags} />
        </div>
        {
          <div className="project-actions">
            <Status value={p.status} />
            <StarButton entity={p.id} />
            {
              <a className="text-link" href={`#/projects/${p.id}/colors`}>
                <Palette size={17} />
                {tr("设计配色")}
              </a>
            }
            <DeleteProject project={p} onDeleted={onDeleted} />
          </div>
        }
      </header>
      <div className="detail-top">
        <div style={{ minWidth: 0 }}>
          <section className="model-stage" aria-label={tr("模型预览")}>
            <div className="model-stage-top">
              <strong>
                {revision || tr("模型预览")} {row?.color_name || (row?.kind === 'reprint' ? tr("重新准备") : '')}
              </strong>
              {current ? (
                <Status value={row.status} />
              ) : row ? (
                <span>{tr("仅预览 · 当前打印目标")} {p.current_revision || tr("未设置")}</span>
              ) : (
                <Status value={p.status} />
              )}
            </div>
            <Suspense fallback={<div className="model-viewer model-loading">{tr("载入三维查看器…")}</div>}>
              <ModelViewer
                key={model || revision}
                url={model}
                cover={cover}
                name={[p.name, revision].filter(Boolean).join(' ')}
                up={row?.up}
              />
            </Suspense>
            <div className="model-stage-bottom">
              {row && <StarButton kind="revision" entity={p.id + ':' + revision} />}
              <span>{tr(row?.summary) || tr("等待模型生成")}</span>
              {model && (
                <a className="text-link" href={model} download>
                  <Download size={15} />
                  GLB
                </a>
              )}
            </div>
          </section>
          <RevisionTimeline rows={rows} selected={revision} projectId={p.id} statusName={statusName} />
          {row && (
            <PrepareRevision
              key={[revision, p.current_revision, p.current_attempt?.id, row.build_sha256].join(':')}
              row={row}
              project={p}
              onPrepared={prepared}
            />
          )}
        </div>{' '}
        <aside className="detail-sidebar" aria-label={tr("本版规格与记录")}>
          <h3>{tr("核验与发打")}</h3>
          {groups.has(id) ? (
            <>
              <p className="muted">{tr("本项目可打印分盘 · 请核对版本")}</p>
              <Plates items={groups.get(id)} open={open} />
            </>
          ) : (
            <p className="muted">{tr("暂无可打印分盘")}</p>
          )}
          <a className="text-link" href={'#/materials?tab=shop&project=' + id}>
            <ShoppingBag size={16} />
            {tr("项目配件")}
          </a>
          <h3>{revision ? revision + (" " + tr("规格")) : tr("设计规格")}</h3>
          <DimensionStrip dimensions={row?.dimensions_mm} />
          {row && (
            <>
              <dl className="spec-list">
                {row.source_revision && (
                  <div>
                    <dt>{tr("来源版本")}</dt>
                    <dd>
                      <a className="text-link" href={`#/projects/${p.id}/${row.source_revision}`}>
                        {row.source_revision}
                      </a>
                    </dd>
                  </div>
                )}
                <div>
                  <dt>{tr("本版任务")}</dt>
                  <dd>{job?.id || tr("暂无记录")}</dd>
                </div>
                {job && (
                  <div>
                    <dt>{tr("作业状态")}</dt>
                    <dd>
                      {statusName(
                        job.receipt_unresolved
                          ? 'dispatch_unknown'
                          : !active && job.state === 'approved'
                            ? 'approval_stale'
                            : job.state,
                      )}
                    </dd>
                  </div>
                )}
                <div>
                  <dt>{tr("切片材料")}</dt>
                  <dd>{material}</dd>
                </div>
                <div>
                  <dt>{tr("下发回执")}</dt>
                  <dd>
                    {job?.has_dispatch_receipt ? (job.receipt_unresolved ? tr("结果待核对") : tr("有记录")) : tr("未知")}
                  </dd>
                </div>
                <div>
                  <dt>{tr("实物验收")}</dt>
                  <dd>{accepted}</dd>
                </div>
              </dl>
              <PartMaterials row={row} />
              {active && job.state === 'awaiting_slice' && (
                <p className="revision-note" role="status">
                  <strong>{tr("任务已创建，等待切片")}</strong>{tr("请让 Agent 核对设备和装料并重新切片。尚未批准或发送打印。")}
                </p>
              )}
            </>
          )}
          {active && !['awaiting_slice', 'slicing', 'slice_failed'].includes(job.state) && (
            <>
              <CurrentAttempt record={job} physicalReview={row.physical_review} />
              {job.receipt_conflict || job.receipt_unresolved || job.state === 'dispatch_unknown' ? (
                <p role="alert" className="attempt-warning">
                  {tr("下发记录待核对，请查验原回执。不会重复发送。")}
                </p>
              ) : (
                <ConfirmationCard key={job.id} projectId={p.id} revision={revision} jobId={job.id} />
              )}
            </>
          )}
        </aside>
      </div>
      <div className="detail-tabs" role="tablist" aria-label={tr("项目内容")}>
        {tabs.map(([v, n]) => (
          <button
            role="tab"
            aria-selected={tab === v}
            key={v}
            className={tab === v ? 'selected' : ''}
            onClick={() => setTab(v)}
          >
            {n}
            {v === 'files' && <span>{downloadable.length}</span>}
            {v === 'prints' && <span>{prints.length}</span>}
          </button>
        ))}
      </div>
      <section className="detail-content" role="tabpanel">
        {tab === 'brief' && (
          <div className="document-columns">
            <article>
              <div className="markdown">
                <ReactMarkdown>{p.brief || tr("需求还在整理中。")}</ReactMarkdown>
              </div>
            </article>
            {
              <article>
                <div className="section-eyebrow">{tr("项目决定")}</div>
                <div className="markdown">
                  <ReactMarkdown>{p.decisions || tr("还没有记录设计决定。")}</ReactMarkdown>
                </div>
                <a className="project-shop-link" href={`#/shop/${p.id}`}>
                  <ShoppingBag size={17} />
                  {tr("项目配件 ·")} {p.shop?.parts_reviewed ? tr("{0} 种", p.shop.count) : tr("待梳理")}
                  <ArrowUpRight size={15} />
                </a>
                {row && !row.parts.length && (
                  <a className="text-link" href={`#/projects/${p.id}/colors`}>
                    <Palette size={16} />
                    {tr("编辑配色草稿")}
                  </a>
                )}
              </article>
            }
          </div>
        )}
        {tab === 'files' &&
          (downloadable.length ? (
            <div className="file-list">
              {downloadable.map((f) => (
                <a key={f.path} href={f.url} download className="file-row">
                  <FileText size={20} />
                  <div>
                    <strong>{f.name}</strong>
                    <span>{f.path}</span>
                  </div>
                  <small>{sizeText(f.size)}</small>
                  <Download size={17} />
                </a>
              ))}
            </div>
          ) : (
            <Empty
              icon={FolderOpen}
              title={tr("本版暂无文件")}
              description={tr("源模型、预览和切片成果将按版本保存在项目中。")}
            />
          ))}
        {tab === 'prints' && <VersionPrints pid={id} revision={revision} />}
        {tab === 'prints' &&
          (prints.length ? (
            <div className="print-list">
              {prints.map((r, i) => (
                <PrintRecord
                  key={r.id}
                  record={r}
                  index={i}
                  current={active && r.id === job.id}
                  review={row?.reviews.find((v) => v.job_id === r.id)}
                />
              ))}
            </div>
          ) : (
            <Empty
              icon={Printer}
              title={tr("本版还没有切片任务")}
              description={tr("准备打印后，新的切片和任务会在对应版本下显示。")}
            />
          ))}
        {tab === 'brief' &&
          (history.length ? (
            <div className="history-list">
              {history.map((r, i) => (
                <article key={i}>
                  <span className="eyebrow">{r.type}</span>
                  <h3>{r.name}</h3>
                  <div className="markdown">
                    <ReactMarkdown>{r.text || r.content || ''}</ReactMarkdown>
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <Empty icon={BookOpen} title={tr("本版尚无验收证据")} description={tr("实物复盘会关联实际版本和作业号。")} />
          ))}
      </section>
    </div>
  );
}
function PrintRecord({ record: r, index, current = false, review }) {
  const reconciliation = r.reconciliation,
    stale = reconciliation && reconciliation.state !== 'current';
  const trial =
      r.state !== 'awaiting_slice' && (r.trial_only === true || r.state === 'awaiting_configuration'),
    duration = estimateDuration(r.estimates?.prediction_seconds),
    weight = estimateWeight(r.estimates?.weight_grams),
    bed = r.curr_bed_type || r.requested_bed_type;
  return (
    <article className="print-record">
      <div className="print-row">
        <Printer size={22} />
        <div>
          <h3>
            {r.name || (trial ? tr("试切片") : tr("打印记录 {0}", index + 1))}
            {current && <span className="print-attempt-current">{tr("当前尝试")}</span>}
          </h3>
          <p>
            {r.revision || r.project_revision || tr("版本待记录")} · {time(r.created_at || r.submitted_at)}
          </p>
          <p>
            {r.id} ·{' '}
            {r.state === 'awaiting_slice'
              ? tr("尚未选择设备")
              : r.mapping?.transport === 'bambu_native'
                ? tr("原生内部存储")
                : tr("打印队列")}
            {r.retry_of ? tr("· 重试来源 {0}", r.retry_of.job_id || r.retry_of) : ''}
          </p>
          {(r.message || r.error) && <p>{r.message || r.error}</p>}
        </div>
        <Status
          value={
            review?.outcome === 'passed'
              ? 'accepted'
              : r.receipt_unresolved
                ? 'dispatch_unknown'
                : trial
                  ? 'awaiting_configuration'
                  : !current && r.state === 'approved'
                    ? 'approval_stale'
                    : r.state || r.status
          }
        />
      </div>
      {r.execution_phase && <p className="print-phase-note">{r.execution_phase}</p>}
      {stale && (
        <p className="print-stale">
          <WifiOff size={15} />
          <span>
            {tr("状态更新不可用，当前显示上次状态。")}
            {reconciliation.last_success_at ? tr("最近更新：{0}", time(reconciliation.last_success_at)) : ''}
          </span>
        </p>
      )}
      {(duration || weight || bed) && (
        <div className="slice-estimates">
          {duration && (
            <div>
              <span>{tr("预计耗时")}</span>
              <strong>{duration}</strong>
            </div>
          )}
          {weight && (
            <div>
              <span>{tr("预计用料")}</span>
              <strong>{weight}</strong>
            </div>
          )}
          {bed && (
            <div>
              <span>{tr("切片板型")}</span>
              <strong>{bed}</strong>
            </div>
          )}
          <p>{tr("耗时与用料为切片估算")}{trial ? tr("；配置核对后再确认打印。") : tr("，以实际打印为准。")}</p>
        </div>
      )}
      {trial && asArray(r.configuration_issues).length > 0 && (
        <details className="configuration-issues">
          <summary>{tr("待核对项目 ·")} {r.configuration_issues.length}</summary>
          <ul>
            {r.configuration_issues.map((issue, i) => (
              <li key={i}>{issue}</li>
            ))}
          </ul>
        </details>
      )}
    </article>
  );
}
function Library({ onDocument }) {
  const [data, setData] = useState(null),
    [error, setError] = useState(''),
    [query, setQuery] = useState(''),
    [category, setCategory] = useState('all');
  useEffect(() => {
    let live = true;
    const load = () =>
      request('/api/library')
        .then((d) => {
          if (live) {
            setData(d);
            setError('');
          }
        })
        .catch((e) => live && setError(e.message));
    load();
    addEventListener('printlab:refresh', load);
    return () => {
      live = false;
      removeEventListener('printlab:refresh', load);
    };
  }, []);
  const docs = asArray(data?.documents).map((d) => ({
      ...d,
      category: d.category?.startsWith('Context')
        ? 'Context'
        : d.category?.split('/')[1] || d.category || 'Library',
    })),
    categories = [...new Set(docs.map((d) => d.category || 'Library'))],
    filtered = docs.filter(
      (d) =>
        (category === 'all' || (d.category || 'Library') === category) &&
        `${d.title} ${d.path}`.toLowerCase().includes(query.toLowerCase()),
    );
  function open(d) {
    if (/\.(pdf|png|jpe?g|webp)$/i.test(d.path)) window.open(d.url, '_blank', 'noopener,noreferrer');
    else onDocument(d);
  }
  return (
    <>
      <header className="page-heading">
        <div>
          <span className="eyebrow">KNOWLEDGE, KEPT CLOSE</span>
          <h1>{tr("资料与经验")}</h1>
          <p>{tr("从可靠资料出发，把自己的经验留给下一件作品。")}</p>
        </div>
        <span className="heading-count">
          {docs.length}
          <small>{tr("份资料")}</small>
        </span>
      </header>
      <div className="library-intro">
        <div>
          <BookOpen size={24} />
          <h3>{tr("原文可追溯，经验有出处")}</h3>
          <p>{tr("官方规格、本机配置与实物经验分别记录。每个新会话都从这些共同资料接手。")}</p>
        </div>
        <div>
          <span className="eyebrow">YOUR WORKSPACE</span>
          <strong>PrintLab / Library</strong>
          <span>{tr("文件本身就是长期资料")}</span>
        </div>
      </div>
      <div className="collection-toolbar library-toolbar">
        <div className="filter-tabs scroll-tabs" role="group" aria-label={tr("资料分类")}>
          <button className={category === 'all' ? 'selected' : ''} onClick={() => setCategory('all')}>
            {tr("全部")}
          </button>
          {categories.map((c) => (
            <button key={c} className={category === c ? 'selected' : ''} onClick={() => setCategory(c)}>
              {categoryNames[c] || c}
            </button>
          ))}
        </div>
        <label className="search-box">
          <Search size={18} />
          <input
            aria-label={tr("搜索资料")}
            placeholder={tr("查找资料")}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
      </div>
      {error ? (
        <Empty icon={AlertCircle} title={tr("暂时无法读取资料")} description={error} />
      ) : !data ? (
        <Loading />
      ) : filtered.length ? (
        <div className="library-list">
          {filtered.map((d) => (
            <button className="library-row" key={d.path} onClick={() => open(d)}>
              <div className="document-icon">
                <FileText size={23} strokeWidth={1.4} />
              </div>
              <div className="document-info">
                <h3>{d.title || d.path.split('/').at(-1)}</h3>
                <span>{d.path}</span>
              </div>
              <span className="category-label">{categoryNames[d.category] || d.category || tr("资料")}</span>
              <ArrowUpRight size={19} />
            </button>
          ))}
        </div>
      ) : (
        <Empty icon={Search} title={tr("没有找到对应资料")} description={tr("换一个关键词或分类。")} />
      )}
    </>
  );
}
function App() {
  const language = useLanguage();
  const english = language === 'en-GB';
  const [settings, setSettings] = useState(''),
    [launch, open] = useState(null),
    [records, setRecords] = useState([]),
    [issue, setIssue] = useState('');
  const info = useSettingsInfo(!!settings);
  const [hash, navigate] = useHash(setSettings),
    [route, query] = hash.split('?'),
    params = new URLSearchParams(query),
    [section, id, version] = route.split('/'),
    active = section,
    [overview, setOverview] = useState(null),
    [error, setError] = useState(''),
    [refreshing, setRefreshing] = useState(false),
    [idea, setIdea] = useState(() => !!pendingIdea()),
    [doc, setDoc] = useState(null),
    [theme, setTheme] = useState(() => {
      try {
        return localStorage.getItem('printlab-theme') || 'dark';
      } catch {
        return 'dark';
      }
    });

  const go = (r) => {
    navigate(r);

    setSettings('');
  };
  const home = active === 'printer',
    historyView = params.get('view') === 'history',
    shop = params.get('tab') === 'shop';
  const monitor = useMonitor(),
    r = monitor.row || {};
  const tone = !monitor.live
    ? 'quiet'
    : ['ERROR', 'FAILED'].includes(r.state) || r.alerts?.some((a) => !a.notice)
      ? 'danger'
      : ['AWAITING_PLATE_CLEAR', 'PAUSED', 'PAUSE'].includes(r.state)
        ? 'warn'
        : 'online';
  const groups = new Map();
  for (const x of records)
    if (x.state === 'prepared') {
      if (!groups.has(x.project_id)) groups.set(x.project_id, []);
      groups.get(x.project_id).push(x);
    }
  useEffect(() => {
    open(null);
  }, [hash]);
  useEffect(() => {
    let seq = 0;
    function update() {
      const n = ++seq;
      request('/api/prepared')
        .then((d) => {
          if (n === seq) {
            setRecords(d.items);
            setIssue('');
          }
        })
        .catch((e) => {
          if (n === seq) {
            setRecords([]);
            setIssue(e.message);
          }
        });
    }
    update();
    addEventListener('printlab:refresh', update);
    const timer = home ? setInterval(update, 30000) : null;
    return () => {
      seq++;
      clearInterval(timer);
      removeEventListener('printlab:refresh', update);
    };
  }, [home]);
  const refreshSequence = useRef(0);
  const [deletedName, setDeletedName] = useState('');
  async function refresh() {
    const sequence = ++refreshSequence.current;
    setRefreshing(true);
    try {
      const data = await request('/api/overview');
      if (sequence !== refreshSequence.current) return;
      applyWorkspaceDefaultLanguage(data.default_language);
      setOverview(data);
      setError('');
      window.dispatchEvent(new Event('printlab:refresh'));
    } catch (e) {
      if (sequence === refreshSequence.current) setError(e.message);
    } finally {
      if (sequence === refreshSequence.current) setRefreshing(false);
    }
  }
  function projectCreated(id) {
    setIdea(false);
    go('projects/' + id);
    refresh();
  }
  function projectDeleted(project) {
    setOverview((current) => ({
      ...current,
      projects: current.projects.filter((p) => p.id !== project.id),
      action_items: asArray(current.action_items).filter((item) => item.project_id !== project.id),
    }));
    if (location.hash === `#/${route}`) {
      setDeletedName(project.name);
      location.replace('#/projects');
      window.scrollTo({ top: 0, behavior: 'instant' });
    }
    refresh();
  }
  useEffect(() => {
    if (route !== 'projects') setDeletedName('');
  }, [route]);
  // The live monitor refreshes independently. Browsing the printer needn't
  // rescan every project's files, history and inventory in the background.
  useEffect(() => {
    if (home) {
      if (!overview) refresh();
      return;
    }
    refresh();
    const id = setInterval(refresh, 30000);
    return () => clearInterval(id);
  }, [home]);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem('printlab-theme', theme);
    } catch {}
  }, [theme]);
  useEffect(() => {
    if (window.parent === window) return;
    const origin = trustedBambuddyOrigin(document.referrer, location.origin);
    if (!origin) return;
    const listener = (e) => {
      if (e.source !== window.parent || e.origin !== origin || e.data?.type !== 'bambuddy:theme') return;
      const t = e.data.theme || e.data.mode;
      if (t === 'light' || t === 'dark') setTheme(t);
    };
    addEventListener('message', listener);
    window.parent.postMessage({ type: 'bambuddy:theme-request' }, origin);
    return () => removeEventListener('message', listener);
  }, []);

  const sections = {
    onboarding: tr("配置与队伍"),
    sender: tr("发送通道与助手"),
    library: tr("资料与经验归档"),
    links: tr("外部入口"),
    about: tr("关于"),
  };
  const body = () => {
    if (home)
      return historyView ? (
        <History onNavigate={go} />
      ) : (
        <PrinterHome onDiagnose={() => setSettings('links')} theme={theme} m={monitor} count={groups.size} />
      );
    if (!overview) return error ? <Empty title={error} /> : <Loading />;
    if (active === 'materials')
      return shop ? (
        <Shop key={hash} projectId={params.get('project')} onNavigate={go} />
      ) : (
        <Stock inventory={overview.inventory} />
      );
    if (id && version === 'colors')
      return (
        <Suspense fallback={<Loading />}>
          <ColorStudio key={id} id={id} modules={overview.device?.material_slots?.modules} />
        </Suspense>
      );
    if (id)
      return (
        <ProjectDetail
          key={id}
          id={id}
          requestedRevision={version}
          onNavigate={go}
          onDeleted={projectDeleted}
          groups={groups}
          open={open}
          refresh={refresh}
          summary={overview.projects.find((x) => x.id === id)}
        />
      );
    return (
      <>
        {deletedName && <p role="status">{tr("已删除「{0}」",deletedName)}</p>}
        <Projects
          tab={active}
          key={hash}
          Modal={Modal}
          {...{ overview, params, records, groups, open, refresh, go, Status, Cover }}
          idea={() => setIdea(true)}
          settings={() => setSettings('onboarding')}
        />
      </>
    );
  };
  return (
    <div
      className="app-shell monitor-shell"
      data-state={tone}
      data-running={tone === 'online' && r.state === 'RUNNING'}
    >
      <aside className="sidebar">
        <a className="brand" href="#/printer">
          <span className="brand-icon">
            <Logo />
          </span>
          <div>
            <strong>PrintLab</strong>
            <small>{tr("我的设计工作室")}</small>
          </div>
        </a>
        <button
          className="quick-idea"
          aria-label={tr("新想法")}
          onClick={() => {
            setIdea(true);
          }}
        >
          <Plus size={18} />
        </button>
        <nav aria-label={tr("主导航")}>
          {tabs.map(({ id, name, icon: Icon }) => (
            <a
              key={id}
              href={`#/${id}`}
              className={active === id ? 'active' : ''}
              aria-current={active === id ? 'page' : undefined}
            >
              <Icon size={21} strokeWidth={1.6} />
              {name}
              {id === 'printer' && <i className="signal" />}
            </a>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <button
            className="native-nav"
            onClick={() => {
              setSettings('onboarding');
            }}
          >
            <Settings2 size={21} />
            {tr("设置")}
          </button>
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="topbar-left">
            <a className="mobile-brand" aria-label={tr("打印机首页")} href="#/printer">
              <Logo />
            </a>
            <span className="topbar-label">PRINTLAB</span>
            <span className="topbar-divider">/</span>
            <span>
              {tabs.find((t) => t.id === active)?.name}
              {id && ' / ' + id}
              {id && version === 'colors' && ' / ' + tr('设计配色')}
            </span>
          </div>
          {home && (
            <div className="choices switch">
              <a aria-current={!historyView ? 'page' : undefined} href="#/printer">
                {tr("实时监看")}
              </a>
              <a aria-current={historyView ? 'page' : undefined} href="#/printer?view=history">
                {tr("打印记录")}
              </a>
            </div>
          )}
          <div className="topbar-actions">
            <button className="language-toggle" title={english ? '切换简体中文' : 'Switch to English'}
              onClick={() => setLanguage(english ? 'zh-CN' : 'en-GB')}>{english ? '中' : 'EN'}</button>
            {(!!r.state || !home) && (
              <a className="live-link" href="#/printer">
                <i className="signal" />
                {r.model || 'X2D'} ·{' '}
                {monitor.live && r.state === 'AWAITING_PLATE_CLEAR'
                  ? tr("打印完成 · 等待清板")
                  : labelFor(monitor)}
                {monitor.live && r.printing && r.progress != null ? ' ' + Math.round(r.progress) + '%' : ''}
              </a>
            )}
            <button
              className="icon-button"
              onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}
              aria-label={theme === 'light' ? tr("切换深色模式") : tr("切换浅色模式")}
              title={tr("切换主题")}
            >
              {theme === 'light' ? <Moon size={18} /> : <Sun size={18} />}
            </button>
            <button
              className={`icon-button ${refreshing ? 'refreshing' : ''}`}
              onClick={home ? () => window.dispatchEvent(new Event('printlab:refresh')) : refresh}
              aria-label={tr("刷新工作室")}
              title={tr("刷新")}
            >
              <RefreshCw size={17} />
            </button>
          </div>
        </header>
        <main id="main-content">
          {!home && error && overview && (
            <div className="stale-banner">
              <WifiOff size={16} />
              {tr("刷新失败，当前显示上次读取的信息。")}<button onClick={refresh}>{tr("重试")}</button>
            </div>
          )}
          {issue && <p role="alert">{tr("待打印记录不可用 ·")} {issue}</p>}
          <div className={home && !historyView ? '' : 'desk'}>
            {active === 'materials' && (
              <div className="choices stock-tabs">
                <a aria-current={!shop ? 'page' : undefined} href="#/materials">
                  {tr("耗材库存")}
                </a>
                <a aria-current={shop ? 'page' : undefined} href="#/materials?tab=shop">
                  {tr("待购配件")}
                </a>
              </div>
            )}
            <Catalogue
              refresh={refresh}
              enabled={['projects', 'models', 'favorites'].includes(active) || (home && historyView)}
            >
              {body()}
            </Catalogue>
          </div>
        </main>
      </div>
      {settings && (
        <div className="drawer settings">
          <Modal title={tr("设置")} onClose={() => setSettings('')} nested={!!doc}>
            <div className="settings-scroll">
              <div className="language-setting">
                <strong>语言 / Language</strong>
                <div className="choices">
                  <button aria-pressed={!english} onClick={() => setLanguage('zh-CN')}>简体中文</button>
                  <button aria-pressed={english} onClick={() => setLanguage('en-GB')}>English</button>
                </div>
              </div>
              <div className="choices">
                {Object.entries(sections).map(([k, title]) => (
                  <button key={k} aria-pressed={settings === k} onClick={() => setSettings(k)}>
                    {title}
                  </button>
                ))}
              </div>
              <div key={settings} className="settings-content">
                {settings === 'about' ? (
                  <About info={info} logo={<Logo />} onDocument={setDoc} />
                ) : settings === 'onboarding' ? (
                  <Onboarding onNavigate={go} onDocument={setDoc} />
                ) : settings === 'library' ? (
                  <>
                    <p>{tr("本地工作空间与 Agent 知识归档")}</p>
                    <Library onDocument={setDoc} />
                  </>
                ) : settings === 'sender' ? (
                  <SenderSetup />
                ) : (
                  <div className="links">
                    <Connection nativeUrl={nativeUrl} />
                    <a
                      href="https://github.com/AFangTeam/PrintLab/blob/main/docs/GETTING_STARTED.md"
                      target="_blank"
                      rel="noreferrer"
                    >
                      {tr("GitHub 使用指南 ↗")}
                    </a>
                  </div>
                )}
              </div>
            </div>
            <button className="settings-credit" onClick={() => setSettings('about')}>
              PrintLab v{info.version} · AFangTeam · PolyForm Noncommercial 1.0.0
            </button>
          </Modal>
        </div>
      )}
      {launch && <PrintLaunchDrawer item={launch} close={() => open(null)} />}
      {idea && <IdeaModal onClose={() => setIdea(false)} onCreated={projectCreated} />}
      {doc && <DocumentModal document={doc} onClose={() => setDoc(null)} />}
    </div>
  );
}
createRoot(document.getElementById('root')).render(<App />);

function PrintLaunchDrawer({ item, close }) {
  return (
    <div className="drawer launch">
      <Modal title={tr("核验与发打")} onClose={close}>
        {needsStudioSenderSetup([item]) && <SenderSetup items={[item]} />}
        <PreparedCard key={item.job_id} item={item} />
      </Modal>
    </div>
  );
}
