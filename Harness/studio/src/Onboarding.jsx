import {t as tr} from './i18n.js';
import React, {useEffect, useState} from 'react';
import {Check, Copy, ArrowRight} from 'lucide-react';
import './onboarding.css';

const roleStates = {
  get pending() { return tr("待建立"); },
  get creating() { return tr("创建结果待核对"); },
  get created() { return tr("已建立，等待首次介绍"); },
  get introduced() { return tr("已介绍并读取共同资料"); },
};

export default function Onboarding({onNavigate, onDocument}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [copyText, setCopyText] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await fetch('/api/onboarding', {cache: 'no-store', signal: controller.signal});
        if (!response.ok) throw new Error(tr("配置读取失败（{0}）", response.status));
        setData(await response.json());
        setError('');
      } catch (failure) {
        if (failure.name !== 'AbortError') setError(failure.message);
      }
    }
    load();
    window.addEventListener('printlab:refresh', load);
    return () => {
      controller.abort();
      window.removeEventListener('printlab:refresh', load);
    };
  }, []);

  async function copySetup() {
    const text = tr("请继续配置我的 PrintLab，工作空间为 {0}。先读取 AGENTS.md、docs/ONBOARDING.md 和 printlab onboarding status，接续已完成的步骤。核对已有角色聊天后，自动建立尚缺的 Mike 和 Sarah 两个独立聊天，让它们读取同一工作空间并分别介绍自己。读取设备和已装材料，再帮我登记其他耗材，按我的设备与使用目标引导第一件作品。", data.workspace);
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setCopyText(text);
    }
  }

  function openDocument(row) {
    onDocument({title: row.name, path: row.path, url: '/api/documents/' + row.path});
  }

  return <div className="onboarding-page">
    <header className="page-heading">
      <div><h1>{tr("配置与队伍")}</h1><p>{tr("共同设备、使用习惯和项目进度，供每个会话接续。")}</p></div>
      {data && <button className="button primary" onClick={copySetup}>
        {copied ? <Check size={17}/> : <Copy size={17}/>}
        {copied ? tr("已复制，粘贴到配置会话") : tr("让 Agent 接着配置")}
      </button>}
    </header>
    {error && <div role="alert" className="inline-error">{error}。{data ? tr("保留上次读取的资料。") : tr("请刷新重试。")}</div>}
    {!data && !error && <p className="muted">{tr("正在读取共同配置…")}</p>}
    {data && <>
      <section className="onboarding-panel">
        <h2>{tr("接下来")}</h2>
        {data.next_actions.length > 0 ? <ul>{data.next_actions.map((action, index) =>
          <li key={`${action.kind}-${index}`}>{tr(action.text)}</li>
        )}</ul> : <p>{tr("基础配置已记录，可以继续自己的作品。")}</p>}
        {data.questions.length > 0 && <details>
          <summary>{tr("首次会话需要补齐的信息")}</summary>
          <ul>{data.questions.map(question => <li key={question.id}>{tr(question.text)}</li>)}</ul>
        </details>}
      </section>
      <div className="onboarding-roles">
        {data.roles.map(role => <section className="onboarding-panel" key={role.role}>
          <h2>{tr(role.title)}</h2>
          <p className="muted">{roleStates[role.status] || role.status}</p>
          {role.first_reply && <details><summary>{tr("首次介绍")}</summary><p className="role-reply">{role.first_reply}</p></details>}
          {role.thread_id && <dl><dt>{tr("聊天标识")}</dt><dd>{role.thread_id}</dd><dt>{tr("运行位置")}</dt><dd>{role.host_id}</dd></dl>}
          {role.status === 'creating' && <p>{tr("先由配置会话核对宿主中的创建结果，再继续登记。")}</p>}
        </section>)}
      </div>
      <section className="onboarding-panel">
        <h2>{tr("我的设备与材料")}</h2>
        <p>{data.device_card?.model || tr("机型待确认")} · {tr(data.device?.message) || tr("实时连接待检查")}</p>
        <p>{data.inventory?.state === 'online' ? tr("库存已读取，当前有 {0} 条料卷记录。", data.inventory.items.length) : tr("库存尚未读取。")}</p>
        <button className="text-link" onClick={() => onNavigate('printer')}>{tr("查看设备与当前装料")}<ArrowRight size={16}/></button>
      </section>
      <section className="onboarding-panel">
        <h2>{tr("共同资料")}</h2>
        <div className="onboarding-documents">{data.shared_documents.filter(row => row.sha256).map(row =>
          <button className="text-link" key={row.name} onClick={() => openDocument(row)}>{row.path}<ArrowRight size={16}/></button>
        )}</div>
        <p className="muted onboarding-path">{data.workspace}</p>
      </section>
    </>}
    {copyText && <label className="field">{tr("复制到配置会话")}<textarea readOnly value={copyText} rows={6} onFocus={event => event.target.select()}/></label>}
  </div>;
}
