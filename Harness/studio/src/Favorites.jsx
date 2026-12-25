import {t as tr} from './i18n.js';
import CopyAgent from './CopyAgent';
import React, { useEffect, useState } from 'react';
import { BookmarkCheck, ArrowUpRight, Search, Box, AlertCircle, X } from 'lucide-react';

const dataUrl = '/api/favorites';
function safeUrl(value) {
  if (!value) return null;
  try {
    const url = new URL(value, location.origin);
    return (url.origin === location.origin || url.protocol === 'https:') && !url.username && !url.password
      ? url.href
      : null;
  } catch {
    return null;
  }
}

export default function Favorites({ list, onNavigate, query, post, refresh }) {
  const [data, setData] = useState(null),
    [error, setError] = useState(''),
    [zoom, setZoom] = useState(null);
  useEffect(() => {
    let live = true;
    const load = () =>
      fetch(dataUrl, { cache: 'no-store' })
        .then((r) => {
          if (!r.ok) throw Error(tr("收藏暂时无法读取"));
          return r.json();
        })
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
  const items = Array.isArray(data?.items) ? data.items : [],
    filtered = items.filter((x) =>
      [x.title, x.material_suggestion, x.source_author, x.reason]
        .join(' ')
        .toLowerCase()
        .includes(query.toLowerCase()),
    );
  return (
    <div className="favorites-page">
      <h2>{tr("灵感收藏")}</h2>
      {error && (
        <div role="alert" className="favorites-intro">
          <AlertCircle size={20} />
          <p>{error}</p>
        </div>
      )}
      {!data && !error ? (
        <p className="muted">{tr("正在读取收藏…")}</p>
      ) : filtered.length ? (
        <div className={list ? 'favorites-grid compact' : 'favorites-grid'}>
          {filtered.map((item) => (
            <FavoriteCard
              key={item.id}
              item={item}
              onNavigate={onNavigate}
              onZoom={setZoom}
              post={post}
              refresh={refresh}
            />
          ))}
        </div>
      ) : (
        data && (
          <div className="empty-state">
            <Search size={32} />
            <h3>{query ? tr("没有匹配的收藏") : tr("这里还没有收藏")}</h3>
            <p>{query ? tr("换一个关键词试试。") : tr("在对话中告诉我想收藏的物件。")}</p>
          </div>
        )
      )}
      {zoom && (
        <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && setZoom(null)}>
          <section
            className="modal modal-wide favorite-zoom"
            role="dialog"
            aria-modal="true"
            aria-label={zoom.title}
            onKeyDown={(e) => e.key === 'Escape' && setZoom(null)}
          >
            <div className="modal-heading">
              <h2>{zoom.title}</h2>
              <button autoFocus className="icon-button" aria-label={tr("关闭大图")} onClick={() => setZoom(null)}>
                <X size={22} />
              </button>
            </div>
            <img src={safeUrl(zoom.preview_url)} alt={zoom.title} referrerPolicy="no-referrer" />
            <p>{zoom.preview_credit}</p>
          </section>
        </div>
      )}
    </div>
  );
}

function FavoriteCard({ item, onNavigate, onZoom, post, refresh }) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  async function promote() {
    setBusy(true);
    try {
      const result = await post('/api/favorites/' + encodeURIComponent(item.id) + '/promote', {});
      onNavigate('projects/' + result.project.id);
      refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  const [failed, setFailed] = useState(false),
    url = safeUrl(item.source_url),
    preview = safeUrl(item.preview_url);
  return (
    <article className="favorite-card">
      <button
        className="favorite-cover"
        style={preview ? { '--image': 'url(' + JSON.stringify(preview) + ')' } : undefined}
        aria-label={tr("放大：{0}", item.title)}
        disabled={failed || !preview}
        onClick={() => onZoom(item)}
      >
        {preview && !failed ? (
          <img src={preview} alt={item.title} referrerPolicy="no-referrer" onError={() => setFailed(true)} />
        ) : (
          <span className="cover-empty">
            <Box size={36} />
            <span>{tr("图片暂不可用，可查看作者原页")}</span>
          </span>
        )}
        <span className="favorite-saved">
          <BookmarkCheck size={16} />
          {tr("灵感")}
        </span>
      </button>
      <div className="favorite-copy">
        <span className="section-eyebrow">{tr(item.category)}</span>
        <h2>{item.title}</h2>
        <p>{item.reason}</p>
        <div className="favorite-material">
          <strong>{item.material_suggestion}</strong>
          <p>{item.color_suggestion}</p>
        </div>
        <details>
          <summary>{tr("适配与选型提醒")}</summary>
          <p>{item.fit_notes}</p>
        </details>
        <div className="favorite-links">
          <CopyAgent
            text={tr("请帮我把灵感「{0}」（来源：{1}）纳入 PrintLab 立项整理并建立受控版本。", item.title, url || item.id)}
          />
          {url && (
            <a className="text-link" href={url} target="_blank" rel="noopener noreferrer">
              {item.source_author || tr("作者原页")}
              <ArrowUpRight size={16} />
            </a>
          )}
          {item.project_id && item.project_exists !== false ? (
            <a className="text-link" href={'#/projects/' + item.project_id}>
              {tr("查看项目")} {item.project_id}
              <ArrowUpRight size={15} />
            </a>
          ) : (
            <button disabled={busy} className="button secondary" onClick={promote}>
              {tr("纳入 PrintLab")}
            </button>
          )}
          {error && <span role="alert">{error}</span>}
        </div>
        <p className="favorite-credit">{item.preview_credit}</p>
      </div>
    </article>
  );
}
