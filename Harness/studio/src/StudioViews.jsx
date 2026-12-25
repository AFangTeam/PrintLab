import {t as tr, getLanguage, translateTagLabel, formatMonth, formatDate} from './i18n.js';
import React, { useState } from 'react';
import { Star, Search, List, Grid2X2, Plus, ChevronRight } from 'lucide-react';
import { requestJson } from './request-json';
import { estimateDuration, estimateWeight, materialEnglishLabel } from './presentation';
import { MaterialInventory } from './Materials';
import CopyAgent from './CopyAgent';
import Favorites from './Favorites';

export async function post(path, body) {
  const session = await requestJson('/api/prepared/session');
  return requestJson(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-PrintLab-CSRF': session.csrf_token },
    body: JSON.stringify(body),
  });
}

export function Plates({ items = [], open }) {
  return (
    <div className="plates">
      {items.map((x) => (
        <button key={x.job_id} onClick={() => open(x)}>
          <span>
            {x.title}
            <small>
              {x.revision} · {estimateDuration(x.estimates?.prediction_seconds) || tr("耗时待核实")} ·{' '}
              {estimateWeight(x.estimates?.weight_grams) || tr("用料待核实")}
            </small>
          </span>
          <ChevronRight size={17} />
        </button>
      ))}
    </div>
  );
}

function SearchBox({ value, set, label }) {
  return (
    <label className="search-box">
      <Search size={16} />
      <input aria-label={label} placeholder={label} value={value} onChange={(e) => set(e.target.value)} />
    </label>
  );
}
export function Stock({ inventory }) {
  const [filter, set] = useState('全部'),
    [q, query] = useState('');
  const items = (inventory?.items || []).filter((m) => {
    const name = materialEnglishLabel(m),
      support = /support|支撑/i.test(name);
    return (
      (filter === '全部' ||
        (filter === '支撑' ? support : !support && name.toUpperCase().includes(filter))) &&
      [name, m.id, m.material_number, m.color, m.name]
        .join(' ')
        .toLowerCase()
        .includes(q.trim().toLowerCase())
    );
  });
  return (
    <>
      <header className="page-heading">
        <h1>{tr("耗材库存")}</h1>
        <span>{items.length} {tr("卷记录")}</span>
      </header>
      <div className="tools">
        <div className="choices">
          {['全部', 'PLA', 'PETG', '支撑', 'TPU'].map((f) => (
            <button key={f} aria-pressed={f === filter} onClick={() => set(f)}>
              {tr(f)}
            </button>
          ))}
        </div>
        <SearchBox label={tr("搜索耗材或料号")} value={q} set={query} />
      </div>
      <MaterialInventory inventory={{ ...inventory, items }} />
    </>
  );
}

function recentlyUpdated(a, b) {
  const left = Date.parse(a.updated_at);
  const right = Date.parse(b.updated_at);
  const byDate = (Number.isFinite(right) ? right : -Infinity) - (Number.isFinite(left) ? left : -Infinity);
  return byDate || Number(b.id.slice(1)) - Number(a.id.slice(1));
}

const Context = React.createContext(null);
export function Catalogue({ refresh, enabled, children }) {
  const [models, setModels] = useState(null),
    [stars, setStars] = useState(null),
    [error, fail] = useState(''),
    [busy, lock] = useState(false);
  const sequence = React.useRef(0);
  React.useEffect(() => {
    if (!enabled) return;
    let live = true,
      generation = 0;
    function load() {
      const n = ++sequence.current,
        batch = ++generation;
      fail('');
      requestJson('/api/stars')
        .then((x) => {
          if (live && n === sequence.current) setStars(x);
        })
        .catch((e) => live && fail(e.message));
      requestJson('/api/models')
        .then((x) => live && batch === generation && setModels(x))
        .catch((e) => live && fail(e.message));
    }
    load();
    addEventListener('printlab:refresh', load);
    return () => {
      live = false;
      removeEventListener('printlab:refresh', load);
    };
  }, [enabled]);
  async function toggle(kind, key, starred) {
    lock(true);
    sequence.current++;
    try {
      const data = await post('/api/stars', { kind, key, starred });
      sequence.current++;
      setStars(data.stars);
      fail('');
    } catch (e) {
      fail(e.message);
    } finally {
      lock(false);
    }
  }
  return (
    <Context.Provider
      value={{
        refresh,
        models,
        setModels,
        stars,
        busy,
        toggle,
        has: (kind, key) => stars?.[kind + 's'].includes(key),
      }}
    >
      {enabled && error && <p role="alert">{error}</p>}
      {children}
    </Context.Provider>
  );
}
export function StarButton({ kind = 'project', entity }) {
  const { stars, has, busy, toggle } = React.useContext(Context);
  const selected = !!has(kind, entity);
  return (
    <span className="star-wrap">
      <button
        className="star-button"
        disabled={!stars || busy}
        aria-label={
          selected
            ? {project:tr('取消收藏项目'),revision:tr('取消收藏版本'),print:tr('取消收藏打印模型')}[kind]
            : {project:tr('收藏项目'),revision:tr('收藏版本'),print:tr('收藏打印模型')}[kind]
        }
        aria-pressed={selected}
        onClick={() => toggle(kind, entity, !selected)}
      >
        <Star size={17} fill={selected ? 'currentColor' : 'none'} />
      </button>
    </span>
  );
}
const date = (m) =>
  m.started_at || m.completed_at
    ? new Date(m.started_at || m.completed_at).toLocaleString(getLanguage(), { hour12: false })
    : tr("时间未记录");
export function VersionPrints({ pid, revision }) {
  const { models } = React.useContext(Context);
  return models?.printed
    .filter((m) => m.project_id === pid && m.revision === revision)
    .map((m) => (
      <div className="event-line" key={m.id}>
        <StarButton kind="print" entity={m.id} />
        {date(m)} · {estimateDuration(m.duration_seconds) || tr("耗时未知")} ·{' '}
        {estimateWeight(m.reported_weight_grams) || tr("用料未知")}
      </div>
    ));
}
function External({ m, refresh, go }) {
  const [busy, set] = useState(false),
    [error, fail] = useState('');
  async function adopt() {
    set(true);
    try {
      const result = await post('/api/models/adopt', { print_id: m.id });
      go('projects/' + result.project.id);
      refresh();
    } catch (e) {
      fail(e.message);
    } finally {
      set(false);
    }
  }
  return (
    <div className="adopt">
      <button className="button secondary" disabled={busy} onClick={adopt}>
        {tr("纳入 PrintLab")}
      </button>
      <CopyAgent
        text={tr("请帮我把外部打印记录「{0}」（id: {1}，来源：{2}）纳入 PrintLab 立项整理并建立受控版本。", m.name, m.id, m.makerworld_url || 'Handy')}
      />
      {error && <small role="alert">{error}</small>}
    </div>
  );
}
const parent = (m) => '#/projects/' + m.project_id + (m.revision ? '/' + m.revision : '');
function ModelDetailDrawer({ m, Modal, Cover, close, ...actions }) {
  const rev = m.entity_kind === 'revision';
  return (
    <div className="drawer model-info">
      <Modal title={tr("模型详情")} onClose={close}>
        <div className="event-line">
          <StarButton kind={rev ? 'revision' : 'print'} entity={rev ? m.key : m.id} />
          <h2>{rev ? m.project_name + ' · ' + m.revision : m.name}</h2>
        </div>
        <div className="plinth">
          <Cover project={{ name: m.name, cover_url: rev ? m.cover_url : m.preview_url }} />
        </div>
        {m.preview_kind === 'archive_thumbnail' && <small>{tr('存档缩略图')}</small>}
        <h3>{tr("标签管理")}</h3>
        <TagEditor kind={rev ? 'revision' : 'print'} entity={rev ? m.key : m.id} tags={m.tags} />
        {!rev && (
          <dl>
            {[
              [tr("打印时间"), date(m)],
              [tr("打印耗时"), estimateDuration(m.duration_seconds)],
              [tr("记录用料"), estimateWeight(m.reported_weight_grams)],
              [
                tr("来源"),
                m.makerworld_url ? (
                  <a className="text-link" href={m.makerworld_url} target="_blank" rel="noreferrer">
                    MakerWorld ↗
                  </a>
                ) : (
                  m.launch_app || (m.external ? 'Handy' : tr("工作台"))
                ),
              ],
            ].map(([key, value]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd>{value || tr("未记录")}</dd>
              </div>
            ))}
          </dl>
        )}
        {m.external ? (
          <External m={m} {...actions} />
        ) : (
          <a className="text-link" href={parent(m)}>
            {tr("打开隶属项目 →")} {m.project_id} {m.project_name} {m.revision}
          </a>
        )}
      </Modal>
    </div>
  );
}
const stamp = (m) => Date.parse(m.started_at || m.completed_at) || 0;
function localDate(m) {
  if (!stamp(m)) return [tr("时间未记录"), tr("时间未记录")];
  const d = new Date(stamp(m));
  return [
    formatMonth(d),
    formatDate(d, {month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hour12:false}),
  ];
}

export function TagEditor({ kind, entity, tags = [] }) {
  const { refresh, models, setModels } = React.useContext(Context);
  const [edited, setEdited] = useState(null),
    [value, input] = useState(''),
    [busy, lock] = useState(false),
    [error, fail] = useState('');
  const list = React.useId();
  async function change(action, tag) {
    if (busy || !tag.trim()) return;
    lock(true);
    fail('');
    try {
      const result = await post('/api/tags', { kind, key: entity, action, tag: tag.trim() });
      setEdited(result.effective_tags);
      input('');
      const collection = kind === 'print' ? 'printed' : 'revisions';
      setModels(
        (old) =>
          old && {
            ...old,
            vocab: result.vocab,
            ...(kind === 'project'
              ? {}
              : {
                  [collection]: old[collection].map((m) =>
                    (m.key || m.id) === entity ? { ...m, tags: result.effective_tags } : m,
                  ),
                }),
          },
      );
      if (kind === 'project') refresh();
    } catch (e) {
      fail(e.message);
    } finally {
      lock(false);
    }
  }
  return (
    <div className="tag-editor" aria-label={tr("标签管理")}>
      {(edited ?? tags).map(({ name, source, inherited }) => {
        const ai = source === 'ai';
        return (
          <span className="chip" data-ai={ai} key={name}>
            #{translateTagLabel(name)} {ai && <small>AI</small>}
            {inherited && <small>{tr("来自项目")}</small>}
            {ai && (
              <button disabled={busy} aria-label={(tr("固化") + " ") + translateTagLabel(name)} onClick={() => change('confirm_ai', name)}>
                ✓
              </button>
            )}
            {(ai || !inherited) && (
              <button
                disabled={busy}
                aria-label={(ai ? (tr("屏蔽") + " ") : (tr("移除") + " ")) + translateTagLabel(name)}
                onClick={() => change(ai ? 'mute_ai' : 'remove_user', name)}
              >
                ×
              </button>
            )}
          </span>
        );
      })}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          change('add_user', value);
        }}
      >
        <input
          list={list}
          disabled={busy}
          aria-label={tr("添加标签")}
          placeholder={tr("+ 添加标签")}
          value={value}
          onChange={(e) => input(e.target.value)}
        />
        <datalist id={list}>
          {models?.vocab?.map((t) => (
            <option key={t} value={t} label={translateTagLabel(t)} />
          ))}
        </datalist>
      </form>
      {error && <small role="alert">{error}</small>}
    </div>
  );
}

export function Projects({ tab, overview, params, groups, records, open, idea, refresh, go, Cover, Modal }) {
  const [q, query] = useState(''),
    [list, setList] = useState(false),
    [filter, select] = useState(0),
    [detail, show] = useState(null);
  const { models, has } = React.useContext(Context);
  const [selected, setSelected] = useState([]),
    [expanded, expand] = useState(false);
  const toggle = (t) =>
    setSelected((prev) => (prev.includes(t) ? prev.filter((x) => x !== t) : [...prev, t]));
  const matches = (row) => selected.every((t) => row.tags?.some((x) => x.name === t));
  const fav = tab === 'favorites',
    project = tab === 'projects',
    scope = params.get('project'),
    ready = project && params.get('ready') === '1';
  const match = (...fields) => fields.join(' ').toLowerCase().includes(q.trim().toLowerCase());
  const projects = overview.projects
    .filter(
      (p) =>
        match(p.id, p.name, p.summary) &&
        (!scope || scope === p.id) &&
        (!ready || groups.has(p.id)) &&
        (fav ? filter < 2 && has('project', p.id) : project && matches(p)),
    )
    .sort(recentlyUpdated);
  const archived = projects.filter((p) => p.status === 'archived'),
    visible = fav ? projects : projects.filter((p) => p.status !== 'archived');
  const old = records.filter((x) => x.state !== 'prepared' && (!scope || scope === x.project_id));
  const printed = models?.printed || [],
    revisions = models?.revisions || [];
  const entries = (
    project
      ? []
      : fav
        ? filter === 0 || filter === 2
          ? [...printed.filter((m) => has('print', m.id)), ...revisions.filter((m) => has('revision', m.key))]
          : []
        : filter
          ? revisions
          : [...printed].sort((a, b) => stamp(b) - stamp(a))
  ).filter(
    (m) => matches(m) && match(m.name, m.project_id, m.project_name, m.revision, m.color_name, m.job_name),
  );
  const filters = project
    ? []
    : fav
      ? [tr("全部"), tr("项目"), tr("模型"), tr("灵感")]
      : [tr("已打印模型 ({0})", printed.length), tr("设计版本 ({0})", revisions.length)];
  const grid = 'works' + (list ? ' rows' : '');
  const counts = new Map();
  for (const row of project ? overview.projects : filter ? revisions : printed)
    for (const { name } of row.tags || []) counts.set(name, (counts.get(name) || 0) + 1);
  const cloud = [...counts].sort((a, b) => b[1] - a[1]);
  function chips(row, kind, key) {
    if (fav) return null;
    return (
      <div className="tag-strip">
        {row.tags?.slice(0, 3).map(({ name, source }) => (
          <button
            key={name}
            className="chip"
            data-ai={source === 'ai'}
            aria-pressed={selected.includes(name)}
            onClick={() => toggle(name)}
          >
            #{translateTagLabel(name)}
            {source === 'ai' && <small>AI</small>}
          </button>
        ))}
        {kind === 'revision' && (
          <button className="chip" onClick={() => show(row)}>
            {tr("管理标签")}
          </button>
        )}
      </div>
    );
  }
  const months = new Map();
  if (tab === 'models' && !filter)
    for (const m of entries) {
      const month = localDate(m)[0];
      if (!months.has(month)) months.set(month, []);
      months.get(month).push(m);
    }
  function card(p) {
    const plates = groups.get(p.id),
      count = models?.print_counts_by_project[p.id];
    return (
      <article className="work" key={p.id}>
        <a href={'#/projects/' + p.id}>
          <div className="plinth" style={background(p.cover_url)}>
            <Cover project={p} />
            {plates && (
              <span>
                <i />
                {tr("可发打 ·")} {plates.length === 1 ? tr("1 盘") : plates.length + " " + tr("盘")}
              </span>
            )}
          </div>
          <div className="caption">
            <strong>{p.name}</strong>
            <small>
              {[
                p.id,
                p.current_revision || tr("未出模型"),
                p.revision_count && tr("{0} 版", p.revision_count),
                count && (count === 1 ? tr("已打 1 次") : tr("已打 {0} 次", count)),
              ]
                .filter(Boolean)
                .join(' · ')}
            </small>
          </div>
        </a>
        {fav && <b className="entity">{tr("项目")}</b>}
        <StarButton entity={p.id} />
        {chips(p)}
        {ready && <Plates items={plates} open={open} />}
      </article>
    );
  }
  function model(m) {
    const rev = m.entity_kind === 'revision',
      url = rev ? m.cover_url : m.preview_url,
      key = rev ? m.key : m.id;
    const Link = rev ? 'a' : 'button';
    return (
      <article className={'work model-card' + (m.external ? ' external' : '')} key={key}>
        <Link {...(rev ? { href: parent(m) } : { onClick: () => show(m) })}>
          <div className="plinth" style={background(url)}>
            <Cover project={{ name: m.name || m.project_name, cover_url: url }} />
            {m.ready_plates?.length > 0 && (
              <span>
                <i />
                {tr("可发打")}
              </span>
            )}
            {['failed', 'unresolved', 'cancelled'].includes(m.status) && (
              <b
                className="problem"
                title={{ failed: tr("失败"), cancelled: tr("取消"), unresolved: tr("待核实") }[m.status]}
              />
            )}
          </div>
          <div className="caption">
            <strong>{rev ? [m.revision, m.color_name || m.project_name].join(' · ') : m.name}</strong>
            {!rev && (
              <small>
                {[
                  localDate(m)[1],
                  estimateDuration(m.duration_seconds) || tr("耗时未知"),
                  estimateWeight(m.reported_weight_grams) || tr("用料未知"),
                ].join(' · ')}
              </small>
            )}
          </div>
        </Link>
        {fav && <b className="entity">{tr("模型")}</b>}
        <StarButton kind={rev ? 'revision' : 'print'} entity={key} />
        {chips(m, rev ? 'revision' : 'print', key)}
        {m.external ? (
          <>
            <small className="owner">{tr("外部模型")}</small>
            <External {...{ m, refresh, go }} />
          </>
        ) : (
          <a className="owner" href={parent(m)}>
            {tr("隶属：")} {m.project_id} {m.project_name} {!rev && m.revision ? ' · ' + m.revision : ''} ↗
          </a>
        )}
      </article>
    );
  }
  return (
    <>
      <header className="page-heading">
        <h1>{project ? tr("项目") : fav ? tr("收藏") : tr("模型")}</h1>
        {project && (
          <button className="button primary" onClick={idea}>
            <Plus size={17} />
            {tr("新想法")}
          </button>
        )}
      </header>
      <div className="tools">
        {!!filters.length && (
          <div className="choices subfilters">
            {filters.map((f, i) => (
              <button
                key={i}
                aria-pressed={filter === i}
                onClick={() => {
                  select(i);
                  setSelected([]);
                }}
              >
                {tr(f)}
              </button>
            ))}
          </div>
        )}
        <SearchBox label={project ? tr("搜索项目或编号") : tr("搜索名称、项目或版本")} value={q} set={query} />
        <div className="choices">
          {[Grid2X2, List].map((Icon, i) => (
            <button
              key={i}
              aria-label={i ? tr("列表") : tr("卡片")}
              aria-pressed={list === !!i}
              onClick={() => setList(!!i)}
            >
              <Icon size={16} />
            </button>
          ))}
        </div>
      </div>
      {!fav && (
        <div className="tag-cloud">
          {cloud.map(
            ([name, n], i) =>
              (expanded || i < 10 || selected.includes(name)) && (
                <button
                  className="chip"
                  key={name}
                  aria-pressed={selected.includes(name)}
                  onClick={() => toggle(name)}
                >
                  #{translateTagLabel(name)}
                  <small>{n}</small>
                </button>
              ),
          )}
          {cloud.length > 10 && (
            <button className="text-link" onClick={() => expand(!expanded)}>
              {expanded ? tr("收起") : tr("更多标签")}
            </button>
          )}
          {!!selected.length && (
            <button className="text-link" onClick={() => setSelected([])}>
              {tr("清除筛选")}
            </button>
          )}
        </div>
      )}
      {ready && (
        <div className="event-line">
          {tr("仅看有可发打切片的项目 (")}{projects.length}){' '}
          <a className="text-link" href="#/works">
            {tr("显示全部")}
          </a>
        </div>
      )}
      {scope && (
        <a className="text-link" href={ready ? '#/prepared' : '#/works'}>
          {scope} {tr("· 清除项目筛选")}
        </a>
      )}
      {months.size ? (
        [...months].map(([month, rows]) => (
          <section key={month}>
            <h2 className="month">
              {month}
              <small>{rows.length}</small>
            </h2>
            <div className={grid}>{rows.map(model)}</div>
          </section>
        ))
      ) : (
        <div className={grid}>
          {visible.map(card)}
          {entries.map(model)}
        </div>
      )}
      {!visible.length && !entries.length && !(fav && (!filter || filter === 3)) && (
        <p className="muted">{!models && !project ? tr("正在读取模型…") : tr("暂无匹配作品")}</p>
      )}
      {project && archived.length > 0 && (
        <details className="expired" open={params.has('archive')}>
          <summary>{tr("已归档项目 (")}{archived.length}{tr(") · 展开查看")}</summary>
          <div className={grid}>{archived.map(card)}</div>
        </details>
      )}
      {ready && old.filter(x => x.operation?.state === 'submitted').map(x => (
        <div key={x.job_id} role="status">
          {x.project_id} · {x.revision} · {x.title} · {x.job_id}
          <button className="button secondary" onClick={() => open(x)}>
            {tr("已提交，等待设备确认")}
          </button>
        </div>
      ))}
      {ready && (
        <details className="expired history-only">
          <summary>{tr("历史失效切片与其他记录 (")}{old.length})</summary>
          {old.map((x) => (
            <p key={x.job_id}>
              {x.project_id} · {x.revision} · {x.title} · {x.state_label} · {x.job_id}
            </p>
          ))}
        </details>
      )}
      {fav && (!filter || filter === 3) && (
        <Favorites list={list} onNavigate={go} query={q} post={post} refresh={refresh} />
      )}
      {detail && <ModelDetailDrawer m={detail} close={() => show(null)} {...{ Modal, Cover, refresh, go }} />}
    </>
  );
}
function background(url) {
  return url ? { '--image': 'url(' + JSON.stringify(url) + ')' } : undefined;
}
