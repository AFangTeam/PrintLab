import {useEffect, useState} from 'react';
import {LockKeyhole} from 'lucide-react';
import {t as tr} from './i18n.js';

const repository = 'https://github.com/AFangTeam/PrintLab';
const credits = [
  ['Text-to-CAD', 'MIT'], ['Bambuddy', 'AGPL-3.0'], ['Bambu Studio'],
  ['React', 'MIT'], ['Three.js', 'MIT'], ['Lucide', 'ISC'],
].map(([name, license]) => ({name, license}));

export function useSettingsInfo(open) {
  const [info, setInfo] = useState({version:'1.1.0'});
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    fetch('/api/about', {signal: controller.signal})
      .then(r => r.ok ? r.json() : null)
      .then(data => { if (data?.version) setInfo(data); })
      .catch(() => {}); // Keep the bundled notice available offline.
    return () => controller.abort();
  }, [open]);
  return info;
}

export function About({info, logo, onDocument}) {
  const repo = info.repository_url || repository;
  function read(name, url) {
    onDocument({name, path:name, url:url || '/api/documents/' + name});
  }
  return <div className="about-stack">
    <section className="info-card">
      <div className="about-title">{logo}<h2>PrintLab</h2><small>v{info.version}</small></div>
      <p>{tr("阿方团队开源的本地 3D 打印工作台")}</p>
      <div className="info-actions">
        <a href={repo} target="_blank" rel="noreferrer">{tr("GitHub 仓库 ↗")}</a>
        <a href={info.issues_url || repo + '/issues'} target="_blank" rel="noreferrer">{tr("反馈问题 ↗")}</a>
      </div>
    </section>
    <section className="info-card">
      <strong>{tr("版权与许可")}</strong>
      <div>{info.copyright || 'Copyright (c) 2026 AFangTeam / 阿方 (Eric)'}<br/>PrintLab — {repo}</div>
      <div><small>{info.license_name || 'PolyForm Noncommercial License 1.0.0'}</small></div>
      <p>{tr("个人、学习、研究与非商业使用免费开源；商业用途或商用分发需另行授权。")}</p>
      <div className="info-actions">
        <button onClick={() => read('LICENSE.md', info.license_doc_url)}>{tr("查看 LICENSE.md")}</button>
        <button onClick={() => read('NOTICE.txt', info.notice_doc_url)}>{tr("查看 NOTICE.txt")}</button>
      </div>
    </section>
    <section className="info-card">
      <strong>{tr("第三方致谢")}</strong>
      <div className="about-credits">{(info.third_party || credits).map(({name,license}) =>
        <span key={name}>{name}{license && <em> ({license})</em>}</span>)}</div>
      <p>{tr("独立工具遵循各自许可，列名不代表上游背书。")}</p>
    </section>
    <section className="info-card privacy"><LockKeyhole size={15}/>{tr("模型、项目与打印机凭据仅保存在本机工作空间，不上传云端。")}</section>
  </div>;
}

export function Connection({nativeUrl}) {
  const [status, setStatus] = useState(null);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setStatus(null);
    fetch('/api/bambuddy/status', {signal:controller.signal})
      .then(r => r.ok ? r.json() : {})
      .then(setStatus)
      .catch(() => { if (!controller.signal.aborted) setStatus({}); });
    return () => controller.abort();
  }, [attempt]);
  const alternate = status?.alternate_found && status.alternate_url;
  const url = alternate || (status?.reachable && (status.active_url || status.configured_url));
  return <section className="info-card connection" aria-live="polite">
    <strong>Bambuddy {url && !alternate && <span className="connected">{tr("服务可达")}</span>}</strong>
    {!status ? <p>{tr("正在检查连接…")}</p> : alternate ? <>
      <b>{tr("配置端口无响应，检测到备用本机端口可达。")}</b>
      <p>{tr("确认地址后，将 Runtime/config.json 中的 bambuddy_url 改为下方地址，再重新检查。")}</p>
    </> : !url && <p>{tr("请启动 Bambuddy 服务，核对 Runtime/config.json 中 bambuddy_url 的端口，再重新检查。")}</p>}
    <div className="info-actions">
      {url && <a href={nativeUrl(url, "/")} target="_blank" rel="noreferrer">{url} ↗</a>}
      <button disabled={!status} onClick={() => retry(n => n+1)}>{tr("重新检查")}</button>
    </div>
  </section>;
}
