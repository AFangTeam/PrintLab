import {changeLanguage, diagnostic, documentTitle, getLanguage, t} from './i18n';
import React,{useState,useEffect,useRef,lazy,Suspense} from 'react';
import {createRoot} from 'react-dom/client';
import ReactMarkdown from 'react-markdown';
import {
  ArrowUpRight, ArrowRight, ArrowLeft, Plus, Grid2X2, LayoutDashboard, BookOpen, Printer, Sun, Moon,
  Search, Box, Check, ChevronDown, ChevronRight, Download, FileText, X, Clock3, Layers3, RefreshCw,
  WifiOff, Settings2, CheckCircle2, AlertCircle, FolderOpen, Menu, ShoppingBag, BookmarkCheck, SquareTerminal,
} from 'lucide-react';
const ModelViewer=lazy(()=>import('./ModelViewer'));
const CodexTerminal=lazy(()=>import('./CodexTerminal'));
import './styles.css';
import './workbench.css';
import {hasCodexTerminal, hasNativeShell, storedTheme, applyTheme} from './desktop';
import ProjectIdea from './ProjectIdea';
import QuickGuide from './QuickGuide';
import Shop from './Shop';
import History from './History';
import Gallery from './Gallery';
import Prepared from './Prepared';
import DeleteProject from './DeleteProject';
import Favorites from './Favorites';
import Onboarding from './Onboarding';
import {AMSSlots,MaterialInventory} from './Materials';
import {CurrentAttempt,ConfirmationCard} from './PrintStatus';
import {trustedBambuddyOrigin,estimateDuration,estimateWeight} from './presentation';

const labels={designing:'Designing',draft:'Draft',built:'Model built',validated:'Model checked',awaiting_review:'Awaiting review',awaiting_approval:'Awaiting print approval',awaiting_configuration:'Trial slice · Setup needed',sliced:'Sliced',approved:'Approved',submitted:'Accepted',dispatching:'Sending',dispatch_unknown:'Verify send result',preparing:'Preparing / Heating',running:'Running · First layer unverified',paused:'Paused',printing:'Printing',awaiting_inspection:'Awaiting part inspection',awaiting_physical_review:'Awaiting physical acceptance',needs_changes:'Needs attention',cancelled:'Cancelled',completed:'Completed',failed:'Needs attention',archived:'Archived',ready:'Ready'};
const kinds={functional:'Functional',sculpture:'Decorative'};
const tabs=[{id:'overview',name:'Overview',icon:LayoutDashboard},{id:'onboarding',name:'Setup & Team',icon:Settings2},{id:'prepared',name:'Prepared Prints',icon:Printer},{id:'projects',name:'Projects',icon:Grid2X2},{id:'history',name:'Print History',icon:Clock3},{id:'favorites',name:'Favorites',icon:BookmarkCheck},{id:'shop',name:'Shopping List',icon:ShoppingBag},{id:'library',name:'Library',icon:BookOpen},{id:'device',name:'Devices',icon:Printer}];
if (hasCodexTerminal) {
 tabs.push({id:'codex',name:'Codex Terminal',icon:SquareTerminal});
}
const categoryNames={Context:'Shared Guidelines',Devices:'Device Documentation',Materials:'Material Guides',References:'Design References',Research:'Research',Library:'Library',context:'Shared Guidelines',device:'Device Documentation',materials:'Material Guides',research:'Research',references:'Design References'};
const date=value=>value&&!Number.isNaN(+new Date(value))?new Intl.DateTimeFormat(getLanguage(),{month:'short',day:'numeric'}).format(new Date(value)):t("No record yet");
const time=value=>{if(!value)return t("Waiting for sync");const d=new Date(value);return Number.isNaN(+d)?t("Time unknown"):d.toLocaleString(getLanguage(),{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})};
const sizeText=n=>!n?'—':n>1048576?`${(n/1048576).toFixed(1)} MB`:`${Math.max(1,Math.round(n/1024))} KB`;
const asArray=v=>Array.isArray(v)?v:[];
async function request(path){const r=await fetch(path,{cache:'no-store'});if(!r.ok)throw new Error(r.status===404?t("Document unavailable"):t("Server returned {0}", r.status));return r.json()}
function statusName(s){return labels[s]?t(labels[s]):s||t("Unspecified")}
function statusClass(s){return ['completed','validated','ready'].includes(s)?'positive':['failed','offline'].includes(s)?'attention':['printing','preparing','running','paused','approved'].includes(s)?'accent':''}
function Status({value}){return <span className={`status ${statusClass(value)}`}><span/>{statusName(value)}</span>}
function Logo(){return <svg width="31" height="34" viewBox="0 0 31 34" fill="none" aria-hidden="true"><path d="M15.5 2 28 9.3v15.4L15.5 32 3 24.7V9.3L15.5 2Z" stroke="currentColor" strokeWidth="1.7"/><path d="m3 9.3 12.5 7.3L28 9.3M15.5 16.6V32M9.3 5.6l12.5 7.3v8.7" stroke="currentColor" strokeWidth="1.7"/></svg>}
function Empty({icon:Icon=Box,title,description,children}){return <div className="empty-state"><Icon size={32} strokeWidth={1.3}/><h3>{title}</h3><p>{description}</p>{children}</div>}
function Loading(){return <div className="loading-layout" aria-label={t("Loading")}><div className="skeleton skeleton-title"/><div className="skeleton skeleton-line"/><div className="skeleton skeleton-hero"/></div>}
function NativeLink({base, path, children, className='text-link'}) {
  if (!base) return null;
  const section = path === '/' ? 'home' : path.slice(1);
  return <a className={className} href={'/api/print-manager/' + section} title={'Bambuddy · ' + base}
    target="_blank" rel="noreferrer">{children}<ArrowUpRight size={16}/></a>;
}
function currentRoute() {
  if (location.hash.startsWith('#/')) return location.hash.slice(2) || 'overview';
  // Older CLI preview links used a query parameter.
  const project = new URLSearchParams(location.search).get('project');
  return /^P\d{3,}$/.test(project) ? 'projects/' + project : 'overview';
}

function useHash() {
  const [hash, setHash] = useState(currentRoute);
  useEffect(() => {
    const changed = () => setHash(currentRoute());
    addEventListener('hashchange', changed);
    return () => removeEventListener('hashchange', changed);
  }, []);
  return [hash, next => { location.hash = '/' + next }];
}

function Modal({title, onClose, children, wide = false, busy = false}) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    const previous = document.activeElement;
    dialog.showModal();
    dialog.querySelector('[data-initial-focus]')?.focus();
    return () => {
      dialog.close();
      previous?.focus();
    };
  }, []);
  return <dialog ref={ref} className={'modal studio-dialog' + (wide ? ' modal-wide' : '')}
    aria-label={title} onCancel={event => {event.preventDefault(); if (!busy) onClose()}}
    onClick={event => {
      if (event.target !== event.currentTarget || busy) return;
      const rect = event.currentTarget.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right ||
          event.clientY < rect.top || event.clientY > rect.bottom) onClose();
    }}>
    <div className="modal-heading"><h2>{title}</h2>
      <button className="icon-button" disabled={busy} aria-label={t('Close')} onClick={onClose}><X size={20}/></button>
    </div>
    {children}
  </dialog>;
}
function DocumentModal({document:doc,onClose}){
 const [text,setText]=useState(null),[error,setError]=useState('');useEffect(()=>{const controller=new AbortController();fetch(doc.url,{signal:controller.signal}).then(r=>{if(!r.ok)throw Error(t("Unable to load document ({0})", r.status));return r.text()}).then(setText).catch(e=>{if(e.name!=='AbortError')setError(e.message)});return()=>controller.abort()},[doc.url]);
 return <Modal title={doc.title||doc.name} onClose={onClose} wide><div className="document-meta"><span>{doc.path}</span><a href={doc.url} download className="text-link"><Download size={16}/>{t("Download original")}</a></div>{error?<div className="inline-error">{error}</div>:text===null?<p className="muted">{t("Loading…")}</p>:<div className="markdown">{/\.md$/i.test(doc.path||'')?<ReactMarkdown>{text}</ReactMarkdown>:<pre className="source-text">{text}</pre>}</div>}</Modal>
}
function Cover({project:p}){const [failed,setFailed]=useState(false);useEffect(()=>setFailed(false),[p.cover_url]);return p.cover_url&&!failed?<img src={p.cover_url} onError={()=>setFailed(true)} alt={t("{0} model preview", p.name)} loading="lazy"/>:<div className="cover-empty"><Box size={44} strokeWidth={1}/><span>{t("Preview pending")}</span></div>}
function ProjectCard({project:p,onOpen}){return <article className="project-card-wrapper"><button className="project-card" onClick={()=>onOpen(p.id)}><div className="project-cover"><Cover project={p}/><span className="cover-id">{p.id}</span><span className="cover-open"><ArrowUpRight size={20}/></span></div><div className="project-card-top"><h3>{p.name}</h3><Status value={p.status}/></div><p>{p.summary||t("Project brief pending.")}</p><div className="project-card-meta"><span>{t(kinds[p.kind]||'Project')}{p.current_revision?` · ${p.current_revision}`:''}</span><span>{date(p.updated_at)}</span></div></button>{p.shop?.confirmed&&<a className="project-shop-link" href={`#/shop/${p.id}`}><ShoppingBag size={16}/>{t("Shop · ")}{p.shop.parts_reviewed?t("{0} part types", p.shop.count):t("Parts review pending")}<ArrowUpRight size={15}/></a>}</article>}
function DeviceSummary({device, base, showSetupLink = true}) {
  const online = device?.state === 'online';
  const unconfigured = !device || device.state === 'unconfigured';
  const waiting = unconfigured ? t('Printer setup') : t('Bambu Lab printer');
  return <section className="device-summary">
    <div className="device-status-line"><Printer size={19}/>
      <span>{online ? t('Connected') : unconfigured ? t('No printer connected') : t('Printer offline')}</span>
      <span className={'connection-dot' + (online ? ' online' : '')}/>
    </div>
    <h2 className="device-name">{device?.printer?.model || device?.printer?.name || waiting}</h2>
    <p>{unconfigured ? t('Connect a printer in Bambuddy to see live status and filament levels.')
      : diagnostic(device?.message) || t('Printer status is currently unavailable.')}</p>
    {base ? <NativeLink base={base} path="/" className="button secondary full">{t('Open print manager')}</NativeLink>
      : showSetupLink && <a className="button secondary full" href="#/device">{t('Set up Bambuddy')}<ArrowRight size={16}/></a>}
  </section>;
}

function LayerIllustration() {
  return <svg className="start-layers" viewBox="0 0 196 192" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round">
      <path d="M98 76 194 130 98 184 2 130Z" fill="var(--panel)" opacity=".65"/>
      <g opacity=".42" strokeWidth="1">
        {[1,2,3,4,5,6,7].map(i => <path key={i} d={'M' + (2+i*12) + ' ' + (130-i*6.75) + 'l96 54M' + (194-i*12) + ' ' + (130-i*6.75) + 'l-96 54'}/>)}
      </g>
      {[0,1,2,3].map(i => <g key={i} transform={'translate(0 ' + (-i*25) + ')'}>
        <path d="M38 119 98 153 158 119V128L98 162 38 128Z" fill="var(--accent-soft)"/>
        <path d="M98 85 158 119 98 153 38 119Z M98 102 68 119 98 136 128 119Z" fill="var(--panel)" fillRule="evenodd"/>
        <path d="M98 153V162M76 123.5 98 111 120 123.5M98 102V111"/>
      </g>)}
  </svg>;
}

function ProjectStart({project, onIdea, onNavigate}) {
  return <section className="start-project">
    {project ? <div className="project-brief">
      <div className="section-eyebrow">{t('Current project')} · {project.id}</div>
      <h2>{project.name}</h2>
      <Status value={project.status}/>
      <p>{project.summary || t('Project brief pending.')}</p>
      <button className="button secondary" onClick={() => onNavigate('projects/' + project.id)}>
        {t('View project')}<ArrowRight size={17}/>
      </button>
    </div> : <div>
      <h2>{t('Start a project')}</h2>
      <p>{t('Save your first design brief with dimensions, materials and references. You can connect a printer later.')}</p>
      <button className="button primary" onClick={onIdea}><Plus size={17}/>{t('New Idea')}</button>
    </div>}
    <LayerIllustration/>
  </section>;
}

function Overview({data, onNavigate, onIdea, onCodex}) {
  const projects = asArray(data.projects).filter(p => p.status !== 'archived')
    .sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || ''));
  const feature = projects[0];
  const pending = asArray(data.action_items).filter(item => item.project_id || data.device?.state !== 'unconfigured');
  const needsSetup = data.onboarding?.next_actions?.length > 0;
  return <>
    <header className="page-heading">
      <div><h1>{t('Overview')}</h1><p>{t('Track your designs, print jobs, and results.')}</p></div>
      {feature && <button className="button primary" onClick={onIdea}><Plus size={18}/>{t('New Idea')}</button>}
    </header>
    <div className="overview-main">
      {feature?.cover_url ? <section className="featured-project">
        <div className="featured-head"><div className="section-eyebrow">{t('Current project')}</div><Status value={feature.status}/></div>
        <button className="featured-visual" onClick={() => onNavigate('projects/' + feature.id)} aria-label={t('Open {0}', feature.name)}>
          <Cover project={feature}/>
        </button>
        <div className="featured-foot">
          <div><h2>{feature.name}</h2><p>{feature.summary || t('Project brief pending.')}</p></div>
          <button className="round-button" onClick={() => onNavigate('projects/' + feature.id)} aria-label={t('View {0}', feature.name)}><ArrowUpRight size={24}/></button>
        </div>
      </section> : <ProjectStart project={feature} onNavigate={onNavigate} onIdea={onIdea}/>}
      <aside className="overview-side">
        <DeviceSummary device={data.device} base={data.print_manager_url}/>
        {feature && <section className="studio-stats">
          {[[projects.length, t('Projects'), 'projects'], [data.library_count ?? 0, t('Documents'), 'library'],
            [data.counts?.active ?? 0, t('Active prints'), 'device']].map(([number, label, route]) =>
              <button key={route} onClick={() => onNavigate(route)}><span className="stat-number">{number}</span><span>{label}</span></button>)}
        </section>}
      </aside>
    </div>
    {needsSetup && <section className="setup-row">
      <Settings2 size={21}/><div>
        <h2>{t('Finish workbench setup')}</h2><p>{t('Review printer details, shared files and team roles.')}</p>
      </div>
      <div className="setup-links">
        <button className="text-link" onClick={() => onNavigate('onboarding')}>{t('View setup')}<ArrowRight size={16}/></button>
        {hasCodexTerminal && <button className="button secondary" onClick={() => onCodex({kind: 'setup'})}>
          <SquareTerminal size={17}/>{t('Set up with Codex')}
        </button>}
      </div>
    </section>}
    {pending.length > 0 && <section className="attention-section">
      <div className="section-heading"><h2>{t('Next Steps')}</h2></div>
      {pending.map((item, index) => <button className="attention-row" key={index}
        onClick={() => onNavigate(item.project_id ? 'projects/' + item.project_id : 'device')}>
        <AlertCircle size={18}/><div><h3>{item.project_id ? item.title : diagnostic(item.title)}</h3>
          <p>{diagnostic(item.detail)}</p></div><ChevronRight size={16}/>
      </button>)}
    </section>}
    {projects.length > 1 && <section className="section-block">
      <div className="section-heading"><h2>{t('Recent Projects')}</h2>
        <button className="text-link" onClick={() => onNavigate('projects')}>{t('All projects')}<ArrowRight size={17}/></button>
      </div>
      <div className="project-grid">{projects.slice(1,4).map(p =>
        <ProjectCard key={p.id} project={p} onOpen={id => onNavigate('projects/' + id)}/>)}</div>
    </section>}
    <Gallery onNavigate={onNavigate}/>
  </>;
}
function ProjectCollection({projects,onNavigate,onIdea}){
 const [query,setQuery]=useState(''),[filter,setFilter]=useState('all');const filtered=projects.filter(p=>(filter==='all'?p.status!=='archived':filter==='archived'?p.status==='archived':p.kind===filter&&p.status!=='archived')&&`${p.name} ${p.id} ${p.summary||''}`.toLowerCase().includes(query.toLowerCase()));
 return <><header className="page-heading"><div><h1>{t("Projects")}</h1><p>{t("Browse designs and track their progress.")}</p><button className="text-link" onClick={()=>onNavigate('history')}>{t("View print history, including jobs started outside PrintLab")}<ArrowRight size={16}/></button></div><button className="button primary" onClick={onIdea}><Plus size={18}/>{t("New Idea")}</button></header><div className="collection-toolbar"><div className="filter-tabs" role="group" aria-label={t("Project categories")}>{[['all',t("All")],['functional',t("Functional")],['sculpture',t("Decorative")],['archived',t("Archived")]].map(([v,n])=><button key={v} aria-pressed={filter===v} className={filter===v?'selected':''} onClick={()=>setFilter(v)}>{n}</button>)}</div><label className="search-box"><Search size={18}/><input aria-label={t("Search projects")} placeholder={t("Search projects")} value={query} onChange={e=>setQuery(e.target.value)}/></label></div>{filtered.length?<div className="project-grid collection-grid">{filtered.map(p=><ProjectCard key={p.id} project={p} onOpen={id=>onNavigate(`projects/${id}`)}/>)}</div>:<Empty icon={FolderOpen} title={query?t("No matching projects"):t("No projects yet")} description={query?t("Try a different search term."):t("Choose New Idea to save your first project.")}/>}</>
}
function DimensionStrip({dimensions}){let d=dimensions;if(d&&!Array.isArray(d))d=[d.x??d.width,d.y??d.depth,d.z??d.height];return <div className="dimensions-strip">{[t("Width"),t("Depth"),t("Height")].map((label,i)=><div key={label}><span>{label}</span><strong>{Number.isFinite(+d?.[i])&&d?.[i]!=null?Number(d[i]).toFixed(1):'—'}<small>mm</small></strong></div>)}</div>}
function ProjectDetail({id,onNavigate,onDeleted,onCodex}){
 const [project, setProject] = useState(null);
 const [error, setError] = useState('');
 const [tab, setTab] = useState('brief');
 const [selectedRevision, setSelectedRevision] = useState(null);
 useEffect(() => {
   let sequence = 0;
   async function load() {
     const current = ++sequence;
     try {
       const next = await request('/api/projects/' + encodeURIComponent(id));
       if (sequence === current) { setProject(next); setError('') }
     } catch (cause) {
       if (sequence === current) setError(cause.message);
     }
   }
   load();
   addEventListener('printlab:refresh', load);
   return () => { sequence++; removeEventListener('printlab:refresh', load) };
 }, [id]);
 if(error)return <Empty icon={AlertCircle} title={t("Project unavailable")} description={diagnostic(error)}><button className="button secondary" onClick={()=>onNavigate('projects')}>{t("Back to projects")}</button></Empty>;if(!project)return <Loading/>;
 const p=project,files=asArray(p.files),revisions=[...new Set(files.map(f=>f.path?.match(/(?:^|\/)(v\d+)(?:\/|$)/)?.[1]).filter(Boolean))].sort().reverse();if(p.current_revision&&!revisions.includes(p.current_revision))revisions.unshift(p.current_revision);
 const revision = revisions.includes(selectedRevision) ? selectedRevision : (p.current_revision || revisions[0]);
 const latest=revision===p.current_revision;const revFiles=files.filter(f=>f.path?.includes(`/${revision}/`));const model=latest?p.model_url:revFiles.find(f=>f.path.endsWith('.glb'))?.url;const cover=latest?p.cover_url:revFiles.find(f=>/cover\.(png|jpe?g)$/.test(f.path))?.url;const downloadable=files.filter(f=>!f.path?.includes('Sessions/')&&!f.path?.includes('Review/')&&!f.path?.endsWith('.lock'));
 const reviews=asArray(p.reviews),sessions=asArray(p.sessions);const history=[...reviews.map(r=>({...r,type:t("Physical review")})),...sessions.map(s=>({...s,type:t("Session handoff")}))];
 return <><button className="breadcrumb" onClick={()=>onNavigate('projects')}><ArrowLeft size={16}/>{t("Projects")}<span>/</span>{p.id}</button><header className="page-heading detail-heading"><div><div className="heading-tags"><span className="eyebrow">{t(kinds[p.kind]||'Project')}</span><Status value={p.status}/></div><h1>{p.name}</h1><p>{p.summary||t("Project brief pending.")}</p></div><div className="project-actions">
   {hasCodexTerminal && <button className="button primary" onClick={() => onCodex({kind: 'project', id: p.id})}><SquareTerminal size={16}/>{t('Continue in Codex')}</button>}<DeleteProject project={p} onDeleted={onDeleted}/></div></header>
 <CurrentAttempt record={p.current_attempt}/>
 {(revisions.length > 0 || model || cover || p.current_attempt) ? <div className="detail-top"><section className="model-stage"><div className="model-stage-top"><span className="section-eyebrow">{t("Model Preview")}</span>{revisions.length>0&&<label className="revision-select"><Layers3 size={16}/><select aria-label={t("Model revision")} value={revision||''} onChange={e=>setSelectedRevision(e.target.value===p.current_revision ? null : e.target.value)}>{revisions.map(v=><option key={v} value={v}>{v}{v===p.current_revision?t(" · Current"):''}</option>)}</select></label>}</div><Suspense fallback={<div className="model-viewer model-loading">{t("Loading 3D viewer…")}</div>}><ModelViewer url={model} cover={cover} name={p.name}/></Suspense><div className="model-stage-bottom"><span>{model?t("3D view · {0}", p.current_attempt?.mapping?.material||asArray(p.current_attempt?.sliced_filament_types).join(' / ')||t("Material unrecorded")):t("Model pending")}</span>{model&&<a className="text-link" href={model} download><Download size={15}/>GLB</a>}</div></section><aside className="detail-sidebar"><div className="section-eyebrow">{t("Design Specifications")}</div><DimensionStrip dimensions={latest?p.dimensions_mm:null}/><dl className="spec-list"><div><dt>{t("Project")}</dt><dd>{p.id}</dd></div><div><dt>{t("Design type")}</dt><dd>{t(kinds[p.kind]||'Unspecified')}</dd></div><div><dt>{t("Current revision")}</dt><dd>{p.current_revision||t("Pending")}</dd></div><div><dt>{t("Print records")}</dt><dd>{asArray(p.prints).length}</dd></div><div><dt>{t("Material")}</dt><dd>{p.current_attempt?.mapping?.material||asArray(p.current_attempt?.sliced_filament_types).join(' / ')||t("Unrecorded")}</dd></div><div><dt>{t("Physical acceptance")}</dt><dd>{p.status==='completed'?t("Completed"):t("Pending")}</dd></div></dl><a className="project-shop-link" href={`#/shop/${p.id}`}><ShoppingBag size={18}/>{t("Shop · ")}{p.shop?.confirmed?(p.shop.parts_reviewed?t("{0} part types", p.shop.count):t("Parts review pending")):t("Build decision pending")}<ArrowUpRight size={16}/></a><div className="approval-note"><CheckCircle2 size={20}/><h3>{p.current_attempt?.has_dispatch_receipt?t("Print job sent"):t("Print approval")}</h3><p>{p.current_attempt?.has_dispatch_receipt?t("The confirmation details are saved below. This view reads the current status."):t("Confirm the exact revision, filament, and plate readiness before sending the job.")}</p></div></aside></div>
 : <div className="project-next">
   <span><Box size={18}/>{t('Model preview pending')}</span>
   <a className="text-link" href={'#/shop/' + p.id}><ShoppingBag size={16}/>{t('Project Parts')}<ArrowRight size={15}/></a>
 </div>}
 {(p.current_revision || p.current_attempt) && <ConfirmationCard projectId={p.id}/>}
 <div className="detail-tabs" role="tablist" aria-label={t("Project contents")}>{[['brief',t("Brief & Decisions")],['files',t("Files")],['prints',t("Slices & Prints")],['review',t("Reviews & Handoffs")]].map(([v,n])=><button role="tab" id={'tab-' + v} aria-controls="project-pane" aria-selected={tab===v}
  tabIndex={tab===v ? 0 : -1} onKeyDown={event => {
    const nodes = Array.from(event.currentTarget.parentNode.children);
    const index = nodes.indexOf(event.currentTarget);
    const next = {ArrowLeft: (index + nodes.length - 1) % nodes.length, ArrowRight: (index + 1) % nodes.length,
      Home: 0, End: nodes.length - 1}[event.key];
    if (next == null) return;
    event.preventDefault();
    nodes[next].focus();
    nodes[next].click();
  }} key={v} className={tab===v?'selected':''} onClick={()=>setTab(v)}>{n}{v==='files'&&<span>{downloadable.length}</span>}</button>)}</div>
 <section className="detail-content" role="tabpanel" id="project-pane" aria-labelledby={"tab-" + tab} tabIndex={0}>{tab==='brief'&&<div className="document-columns"><article><div className="section-eyebrow">{t("Design Brief")}</div><div className="markdown"><ReactMarkdown>{p.brief||t("Project brief pending.")}</ReactMarkdown></div></article><article><div className="section-eyebrow">{t("Past Decisions · See the confirmation card for the current job")}</div><div className="markdown"><ReactMarkdown>{p.decisions||t("No design decisions recorded yet.")}</ReactMarkdown></div></article></div>}
 {tab==='files'&&(downloadable.length?<div className="file-list">{downloadable.map(f=><a key={f.path} href={f.url} download className="file-row"><FileText size={20}/><div><strong>{f.name||f.path.split('/').at(-1)}</strong><span>{f.path}</span></div><small>{sizeText(f.size)}</small><Download size={17}/></a>)}</div>:<Empty icon={FolderOpen} title={t("No files yet")} description={t("Source models, previews, and slices appear here by revision.")}/>)}
 {tab==='prints'&&(asArray(p.prints).length?<div className="print-list">{p.prints.map((r,i)=><PrintRecord key={r.id||i} record={r} index={i} current={r.id===p.current_attempt?.id}/>)}</div>:<Empty icon={Printer} title={t("No print records yet")} description={t("Review the model and trial slice before approving a print.")}/>)}
 {tab==='review'&&(history.length?<div className="history-list">{history.map((r,i)=><article key={i}><span className="eyebrow">{r.type}</span><h3>{r.name}</h3><div className="markdown"><ReactMarkdown>{r.text||r.content||''}</ReactMarkdown></div></article>)}</div>:<Empty icon={BookOpen} title={t("No reviews or handoffs yet")} description={t("Session handoffs, part measurements, and feedback appear here.")}/>)}</section>
 </>
}
function PrintRecord({record:r,index,current=false}){
 const reconciliation=r.reconciliation,stale=reconciliation&&reconciliation.state!=='current';const trial=r.trial_only===true||r.state==='awaiting_configuration',duration=estimateDuration(r.estimates?.prediction_seconds),weight=estimateWeight(r.estimates?.weight_grams),bed=r.curr_bed_type||r.requested_bed_type;
 return <article className="print-record"><div className="print-row"><Printer size={22}/><div><h3>{r.name||(trial?t("Trial Slice"):t("Print {0}", index+1))}{current&&<span className="print-attempt-current">{t("Current attempt")}</span>}</h3><p>{r.revision||r.project_revision||t("Revision unrecorded")} · {time(r.created_at||r.submitted_at)}</p><p>{r.id} · {r.mapping?.transport==='bambu_native'?t("Native internal storage"):t("Print Queue")}{r.retry_of?t(" · Retry of {0}", r.retry_of.job_id||r.retry_of):''}</p>{(r.message||r.error)&&<p>{diagnostic(r.message||r.error)}</p>}</div><Status value={trial?'awaiting_configuration':r.state||r.status}/></div>{r.execution_phase&&<p className="print-phase-note">{diagnostic(r.execution_phase)}</p>}{stale&&<p className="print-stale"><WifiOff size={15}/><span>{t("Showing the last known status while updates are unavailable.")}{reconciliation.last_success_at?t(" Last updated: {0}", time(reconciliation.last_success_at)):''}</span></p>}{(duration||weight||bed)&&<div className="slice-estimates">{duration&&<div><span>{t("Estimated time")}</span><strong>{duration}</strong></div>}{weight&&<div><span>{t("Estimated filament")}</span><strong>{weight}</strong></div>}{bed&&<div><span>{t("Sliced plate type")}</span><strong>{bed}</strong></div>}<p>{t("Times and filament usage are slicer estimates.")}{trial?t(" Verify the setup before approving the print."):t(" Actual results may vary.")}</p></div>}{trial&&asArray(r.configuration_issues).length>0&&<details className="configuration-issues"><summary>{t("Checks needed · ")}{r.configuration_issues.length}</summary><ul>{r.configuration_issues.map((issue,i)=><li key={i}>{diagnostic(issue)}</li>)}</ul></details>}</article>
}
function Library({onDocument}){
 const [data,setData]=useState(null),[error,setError]=useState(''),[query,setQuery]=useState(''),[category,setCategory]=useState('all');useEffect(()=>{let live=true;const load=()=>request('/api/library').then(d=>{if(live){setData(d);setError('')}}).catch(e=>live&&setError(e.message));load();addEventListener('printlab:refresh',load);return()=>{live=false;removeEventListener('printlab:refresh',load)}},[]);const docs=asArray(data?.documents).map(d=>({...d,title:documentTitle(d),category:d.category?.startsWith('Context')?'Context':d.category?.split('/')[1]||d.category||'Library'})),categories=[...new Set(docs.map(d=>d.category||'Library'))],filtered=docs.filter(d=>(category==='all'||(d.category||'Library')===category)&&`${d.title} ${d.path}`.toLowerCase().includes(query.toLowerCase()));
 function open(d){if(/\.(pdf|png|jpe?g|webp)$/i.test(d.path))window.open(d.url,'_blank','noopener,noreferrer');else onDocument(d)}
 return <><header className="page-heading"><div><h1>{t("Library")}</h1><p>{t("Browse references and lessons from past projects.")}</p></div><span className="heading-count">{docs.length}<small>{t("Documents")}</small></span></header><div className="library-intro"><div><BookOpen size={24}/><h3>{t("Workspace references")}</h3><p>{t("Access official specifications, local configuration, and lessons from previous prints.")}</p></div><div><span className="eyebrow">{t("YOUR WORKSPACE")}</span><strong>PrintLab / Library</strong><span>{t("Local workspace files")}</span></div></div><div className="collection-toolbar library-toolbar"><div className="filter-tabs scroll-tabs" role="group" aria-label={t("Document categories")}><button aria-pressed={category==='all'} className={category==='all'?'selected':''} onClick={()=>setCategory('all')}>{t("All")}</button>{categories.map(c=><button key={c} aria-pressed={category===c} className={category===c?'selected':''} onClick={()=>setCategory(c)}>{t(categoryNames[c]||c)}</button>)}</div><label className="search-box"><Search size={18}/><input aria-label={t("Search documents")} placeholder={t("Search documents")} value={query} onChange={e=>setQuery(e.target.value)}/></label></div>{error?<Empty icon={AlertCircle} title={t("Documents are currently unavailable")} description={diagnostic(error)}/>:!data?<Loading/>:filtered.length?<div className="library-list">{filtered.map(d=><button className="library-row" key={d.path} onClick={()=>open(d)}><div className="document-icon"><FileText size={23} strokeWidth={1.4}/></div><div className="document-info"><h3>{d.title||d.path.split('/').at(-1)}</h3><span>{d.path}</span></div><span className="category-label">{t(categoryNames[d.category]||d.category||'Document')}</span><ArrowUpRight size={19}/></button>)}</div>:<Empty icon={Search} title={t("No matching documents")} description={t("Try a different search term or category.")}/>}</>
}
function DevicePage({data, onRefresh, refreshing, onDocument, onCodex}) {
  const device = data.device || {};
  const raw = device.printer || {};
  const inventory = data.inventory || {state: 'unconfigured', items: []};
  const manager = data.print_manager_url;
  const online = device.state === 'online';
  const setup = device.state === 'unconfigured';
  const remaining = raw.remaining_minutes ?? raw.remaining_time;
  const metrics = [
    [t('Print progress'), raw.progress, '%'],
    [t('Nozzle temperature'), raw.nozzle_temp ?? raw.temperatures?.nozzle ?? raw.temperatures?.nozzle_temp, ' °C'],
    [t('Bed temperature'), raw.bed_temp ?? raw.temperatures?.bed ?? raw.temperatures?.bed_temp, ' °C'],
    [t('Time remaining'), remaining == null ? null : t('{0} min', remaining), ''],
  ];
  return <>
    <header className="page-heading">
      <div><h1>{t('Device & Materials')}</h1><p>{t('View printer telemetry, loaded filament, and Bambuddy inventory.')}</p></div>
      <button className="button secondary" disabled={refreshing} onClick={onRefresh}>
        <RefreshCw size={17}/>{refreshing ? t('Checking…') : t('Refresh status')}
      </button>
    </header>
    <div className="device-page-grid">
      <DeviceSummary device={device} base={manager} showSetupLink={false}/>
      {setup ? <section className="device-live connection-help">
        <h2>{t('Bambuddy setup')}</h2>
        {manager ? <p>{t('Print manager found at {0}.', manager)}</p> :
          <p>{t('Start Bambuddy, then refresh. If you use a different address, update bambuddy_url in Runtime/config.json.')}</p>}
        <ol>
          <li>{t('Add your printer in Bambuddy and create a dedicated read-only API key.')}</li>
          <li>{t('Save the key as read_api_key in Runtime/private/bambuddy.json. Keep it out of chats.')}</li>
          <li>{t('Set bambuddy_url and printer_id in Runtime/config.json, then refresh status.')}</li>
        </ol>
        <div className="setup-links">
          <a className="text-link" href="https://wiki.bambuddy.cool/getting-started/installation/" target="_blank" rel="noreferrer">
            {t('Bambuddy installation guide')}<ArrowUpRight size={16}/>
          </a>
          {hasCodexTerminal && <button className="text-link" onClick={() => onCodex({kind: 'device'})}>
            <SquareTerminal size={16}/>{t('Set up with Codex')}
          </button>}
          {hasNativeShell && <a className="text-link" href="printlab://workspace">
            <FolderOpen size={16}/>{t('Open workspace folder')}
          </a>}
        </div>
      </section> : <section className="device-live">
        <div className="section-heading"><h2>{online ? (device.stale ? t('Status out of date') : t('Current status')) : t('Waiting for printer data')}</h2>
          <span className="updated-note">{time(device.updated_at)}</span>
        </div>
        <div className="live-metrics">{metrics.map(([label, value, unit]) =>
          <div key={label}><span>{label}</span><strong>{value == null ? '—' : String(value) + unit}</strong></div>)}
        </div>
        <div className="device-data-note">{online ? <CheckCircle2 size={17}/> : <WifiOff size={17}/>}
          <span>{online ? (device.stale ? t('The printer is online. The telemetry timestamp is missing or out of date.') : t('Showing the latest printer telemetry.')) : t('Temperature and progress are unavailable until the printer reports them.')}</span>
        </div>
      </section>}
    </div>
    {!setup && !manager && <section className="onboarding-panel">
      <h2>{t('Bambuddy setup')}</h2>
      <p>{t('Start Bambuddy, then refresh. If you use a different address, update bambuddy_url in Runtime/config.json.')}</p>
      <a className="text-link" href="https://wiki.bambuddy.cool/getting-started/installation/" target="_blank" rel="noreferrer">
        {t('Bambuddy installation guide')}<ArrowUpRight size={16}/>
      </a>
    </section>}
    {!setup && <AMSSlots device={device} onRefresh={onRefresh}/>}
    {(!setup || inventory.state === 'online' || manager) && <section className="section-block">
      <div className="section-heading"><h2>{t('Filament Inventory')}</h2>
        <NativeLink base={manager} path="/inventory">{t('Manage inventory')}</NativeLink>
      </div>
      {setup && inventory.state !== 'online' ? <p className="muted">{t('Connect Bambuddy with read access to see registered spools here.')}</p>
        : <MaterialInventory inventory={inventory}/>}
    </section>}
    <section className="device-shortcuts">
      {manager ? <>
        <NativeLink base={manager} path="/queue" className="shortcut"><Layers3 size={23}/><div><strong>{t('Print Queue')}</strong><span>{t('View queued jobs')}</span></div></NativeLink>
        <NativeLink base={manager} path="/archives" className="shortcut"><Clock3 size={23}/><div><strong>{t('Print History')}</strong><span>{t('View print and archive records')}</span></div></NativeLink>
      </> : <>
        <a href="#/prepared" className="shortcut"><Layers3 size={23}/><div><strong>{t('Prepared Prints')}</strong><span>{t('Review local print jobs')}</span></div><ArrowRight size={16}/></a>
        <a href="#/history" className="shortcut"><Clock3 size={23}/><div><strong>{t('Print History')}</strong><span>{t('View captured records')}</span></div><ArrowRight size={16}/></a>
      </>}
      <button className="shortcut" onClick={() => onDocument({title: t('Local Printer Configuration'), path: 'Library/Devices/X2D/installed.md', url: '/api/documents/Library/Devices/X2D/installed.md'})}>
        <Settings2 size={23}/><div><strong>{t('Printer Configuration')}</strong><span>{t('Firmware, nozzles, and filament setup')}</span></div><ArrowUpRight size={16}/>
      </button>
    </section>
  </>;
}

function App(){
  const [language, setLanguage] = useState(getLanguage);
  const [route, navigate] = useHash();
  const [overview, setOverview] = useState(null);
  const [error, setError] = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const [idea, setIdea] = useState(false);
  const [saving, setSaving] = useState(false);
  const [guide, setGuide] = useState(false);
  const [doc, setDoc] = useState(null);
  const [theme, setTheme] = useState(storedTheme);
  const [mobileMenu, setMobileMenu] = useState(false);
  const [codexOpened, setCodexOpened] = useState(route === 'codex');
  const [codexActive, setCodexActive] = useState(false);
  const [codexTask, setCodexTask] = useState(null);
  const [deletedName, setDeletedName] = useState('');
  const refreshSequence = useRef(0);
  const lastRoute = useRef(route);
  const menuButton = useRef(null);
  const sidebar = useRef(null);
  const active = route.split('/')[0];
  function go(section) {
    navigate(section);
    setMobileMenu(false);
    setGuide(false);
  }
  function openCodex(task) {
    setCodexTask(task);
    go('codex');
  }
  function openIdea() {
    setGuide(false);
    setIdea(true);
  }
  async function refresh() {
    const sequence = ++refreshSequence.current;
    setRefreshing(true);
    try {
      const data = await request('/api/overview');
      if (sequence !== refreshSequence.current) return;
      setOverview(data);
      setError('');
      window.dispatchEvent(new Event('printlab:refresh'));
    } catch (cause) {
      if (sequence === refreshSequence.current) setError(cause.message);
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
    setOverview(current => ({
      ...current,
      projects: current.projects.filter(p => p.id !== project.id),
      action_items: asArray(current.action_items).filter(item => item.project_id !== project.id),
    }));
    if (codexTask?.id === project.id) setCodexTask(null);
    if (currentRoute() === route) {
      setDeletedName(project.name);
      location.replace('#/projects');
    }
    refresh();
  }
  useEffect(() => {
    if (route !== 'projects') setDeletedName('');
    if (route === 'codex') setCodexOpened(true);
    if (lastRoute.current === 'codex' && route !== 'codex') refresh();
    lastRoute.current = route;
    window.scrollTo({top: 0, behavior: 'instant'});
    setMobileMenu(false);
  }, [route]);
  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 30000);
    function disconnected() {
      ++refreshSequence.current;
      setRefreshing(false);
      setError(t('The local workbench stopped. Reconnect to restart it.'));
      clearInterval(id);
    }
    if (hasNativeShell) window.addEventListener('printlab:disconnected', disconnected);
    return () => {
      clearInterval(id);
      window.removeEventListener('printlab:disconnected', disconnected);
    };
  }, []);
  useEffect(() => { applyTheme(theme) }, [theme]);
  useEffect(() => {
    const narrow = matchMedia('(max-width: 640px)');
    function resize() { if (!narrow.matches) setMobileMenu(false) }
    function key(event) {
      if (event.key === 'Escape') {
        setMobileMenu(false);
        menuButton.current?.focus();
      }
    }
    if (mobileMenu) {
      sidebar.current?.querySelector('a.active')?.focus();
      document.addEventListener('keydown', key);
    }
    narrow.addEventListener('change', resize);
    return () => {
      narrow.removeEventListener('change', resize);
      document.removeEventListener('keydown', key);
    };
  }, [mobileMenu]);
  useEffect(() => {
    if (window.parent === window) return;
    const origin = trustedBambuddyOrigin(document.referrer, location.origin);
    if (!origin) return;
    const listener = event => {
      if (event.source !== window.parent || event.origin !== origin || event.data?.type !== 'bambuddy:theme') return;
      const value = event.data.theme || event.data.mode;
      if (value === 'light' || value === 'dark') setTheme(value);
    };
    addEventListener('message', listener);
    window.parent.postMessage({type: 'bambuddy:theme-request'}, origin);
    return () => removeEventListener('message', listener);
  }, []);

  function reconnect() {
    if (hasNativeShell) location.href = 'printlab://retry';
    else refresh();
  }
  function body() {
    if (!overview) return error ? <Empty icon={WifiOff} title={t('Workbench unavailable')} description={diagnostic(error)}>
      <button className="button primary" onClick={reconnect}><RefreshCw size={16}/>{t('Reconnect')}</button>
    </Empty> : <Loading/>;
    if (route.startsWith('projects/')) return <ProjectDetail key={route} id={route.split('/')[1]} onNavigate={go}
      onDeleted={projectDeleted} onCodex={openCodex}/>;
    if (route === 'projects') return <>
      {deletedName && <p className="project-deleted-notice" role="status"><Check size={17}/>{t('Deleted “{0}” and its local project files.', deletedName)}</p>}
      <ProjectCollection projects={asArray(overview.projects)} onNavigate={go} onIdea={openIdea}/>
    </>;
    if (active === 'shop') return <Shop key={route} projectId={route.split('/')[1]} onNavigate={go}/>;
    if (route === 'onboarding') return <Onboarding onNavigate={go} onDocument={setDoc} onCodex={openCodex}/>;
    if (route === 'prepared') return <Prepared/>;
    if (route === 'history') return <History onNavigate={go}/>;
    if (route === 'favorites') return <Favorites onNavigate={go}/>;
    if (route === 'library') return <Library onDocument={setDoc}/>;
    if (route === 'device') return <DevicePage data={overview} onRefresh={refresh} refreshing={refreshing} onDocument={setDoc} onCodex={openCodex}/>;
    return <Overview data={overview} onNavigate={go} onIdea={openIdea} onCodex={openCodex}/>;
  }
  return <div className="app-shell">
    <aside ref={sidebar} id="workspace-sidebar" className={'sidebar' + (mobileMenu ? ' menu-open' : '')}>
      <a className="brand" href="#/overview" aria-label={t('PrintLab home')} onClick={() => setMobileMenu(false)}>
        <span className="brand-icon"><Logo/></span>
        <div><strong>PrintLab</strong><small>{t('Design Studio')}</small></div>
      </a>
      <nav aria-label={t('Main navigation')}>
        {tabs.map(({id, name, icon: Icon}) =>
          <a key={id} href={'#/' + id} title={t(name)} onClick={() => setMobileMenu(false)}
             className={active === id ? 'active' : ''} aria-current={active === id ? 'page' : undefined}>
            <Icon size={19} strokeWidth={1.7} aria-hidden="true"/>{t(name)}
            {id === 'projects' && overview && <span className="nav-count" aria-hidden="true">{asArray(overview.projects).length}</span>}
            {id === 'codex' && codexActive && <span className="session-dot" aria-hidden="true" title={t('Session active')}/>}
          </a>)}
      </nav>
      <div className="sidebar-bottom">
        <button className="native-nav" title={t('User Guide')} onClick={() => {setMobileMenu(false); setGuide(true)}}>
          <BookOpen size={18}/>{t('User Guide')}
        </button>
        {overview?.print_manager_url
          ? <NativeLink base={overview.print_manager_url} path="/" className="native-nav"><Printer size={18}/>Bambuddy</NativeLink>
          : <a href="#/device" title="Bambuddy" onClick={() => setMobileMenu(false)} className="native-nav"><Printer size={18}/>Bambuddy</a>}
        {hasNativeShell ? <a className="workspace-indicator" href="printlab://workspace" onClick={() => setMobileMenu(false)}>
          <FolderOpen size={18}/><div><strong>{t('Personal Workspace')}</strong><span>{t('Open workspace folder')}</span></div>
        </a> : <div className="workspace-indicator">
          <FolderOpen size={18}/><div><strong>{t('Personal Workspace')}</strong><span>{t('Local files')}</span></div>
        </div>}
      </div>
    </aside>
    {mobileMenu && <div className="menu-scrim" onClick={() => setMobileMenu(false)}/>}
    <div className="main-shell">
      <header className="topbar">
        <div className="topbar-left">
          <button ref={menuButton} className="icon-button mobile-menu-button" onClick={() => setMobileMenu(!mobileMenu)}
             aria-label={mobileMenu ? t('Close navigation') : t('Open navigation')} aria-expanded={mobileMenu} aria-controls="workspace-sidebar">
            {mobileMenu ? <X size={22}/> : <Menu size={22}/>}
          </button>
          <span className="topbar-label">{t('Design Studio')}</span><span className="topbar-divider">/</span>
          <span>{t(tabs.find(tab => tab.id === active)?.name || 'Overview')}</span>
        </div>
        <div className="topbar-actions" inert={mobileMenu}>
          <div className="language-control">
            <select className="language-select" aria-label={t('Language')} value={language} onChange={event => setLanguage(changeLanguage(event.target.value))}>
              <option value="en" lang="en">English</option><option value="zh-CN" lang="zh-CN">简体中文</option>
            </select>
            <ChevronDown size={14} aria-hidden="true"/>
          </div>
          <button className="icon-button" onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}
            aria-label={theme === 'light' ? t('Switch to dark mode') : t('Switch to light mode')} title={t('Switch theme')}>
            {theme === 'light' ? <Moon size={18}/> : <Sun size={18}/>}
          </button>
          <button className={'icon-button' + (refreshing ? ' refreshing' : '')} onClick={refresh}
            disabled={refreshing} aria-label={t('Refresh workbench')} title={t('Refresh')}><RefreshCw size={17}/></button>
        </div>
      </header>
      <main id="main-content" inert={mobileMenu}>
        {error && overview && <div className="stale-banner" role="alert"><WifiOff size={16}/>{t('Refresh failed. Showing the last known data.')}<button onClick={reconnect}>{t('Reconnect')}</button></div>}
        {route !== 'codex' && body()}
        {(codexOpened || route === 'codex') && <div className="codex-route" hidden={route !== 'codex'}>
          <Suspense fallback={<Loading/>}>
            <CodexTerminal visible={route === 'codex'} task={codexTask} onDismiss={() => setCodexTask(null)} onActivity={setCodexActive}/>
          </Suspense>
        </div>}
        <footer className="page-footer"><span>PrintLab</span>
          <span>{overview?.updated_at ? t('Data refreshed {0}', time(overview.updated_at)) : t('Local Workspace')}</span>
        </footer>
      </main>
    </div>
    {idea && <Modal title={t('New Project Idea')} busy={saving} onClose={() => setIdea(false)}>
      <ProjectIdea onCreated={projectCreated} onBusy={setSaving}/>
    </Modal>}
    {guide && <Modal title={t('User Guide')} onClose={() => setGuide(false)}>
      <QuickGuide onNavigate={go} onIdea={openIdea}/>
    </Modal>}
    {doc && <DocumentModal document={doc} onClose={() => setDoc(null)}/>}
  </div>;
}
applyTheme(storedTheme());
changeLanguage(getLanguage(), {notify: false});
createRoot(document.getElementById('root')).render(<App/>);
