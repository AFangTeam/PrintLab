import {diagnostic, t} from './i18n';
import React, {useEffect, useState} from 'react';
import {Check, Copy, ArrowRight, SquareTerminal} from 'lucide-react';
import './onboarding.css';
import {hasCodexTerminal} from './desktop';

const roleStates = {
  pending: 'Pending creation',
  creating: 'Creation needs verification',
  created: 'Created · Awaiting introduction',
  introduced: 'Introduced and briefed',
};

export default function Onboarding({onNavigate, onDocument, onCodex}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [copyText, setCopyText] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await fetch('/api/onboarding', {cache: 'no-store', signal: controller.signal});
        if (!response.ok) throw new Error(t("Unable to load setup ({0})", response.status));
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
    const text = t("Continue setting up PrintLab in {0}. Read AGENTS.md and docs/ONBOARDING.md, then run printlab onboarding status and resume the remaining steps. Check for existing Mike and Sarah role chats. Create any missing role chats and ask each to read the shared workspace and introduce themselves. Check the printer and loaded filament, help me register other supplies, and guide my first project using my equipment and goals.", data.workspace);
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
      <div><h1>{t("Setup & Team")}</h1><p>{t("Review the printer, team roles, and shared workspace.")}</p></div>
      {data && <div className="setup-actions">
        {hasCodexTerminal && <button className="button primary" onClick={() => onCodex({kind: 'setup'})}>
          <SquareTerminal size={17}/>{t('Set up with Codex')}
        </button>}
        <button className={hasCodexTerminal ? 'text-link' : 'button primary'} onClick={copySetup}>
        {copied ? <Check size={17}/> : <Copy size={17}/>}
        {copied ? t("Copied. Paste into the setup chat") : t("Copy setup instructions")}
        </button>
      </div>}
    </header>
    {error && <div role="alert" className="inline-error">{t(error)}. {data ? t("Showing the last loaded information.") : t("Refresh to try again.")}</div>}
    {!data && !error && <p className="muted">{t("Loading workspace setup…")}</p>}
    {data && <>
      <section className="onboarding-panel">
        <h2>{t("Next Steps")}</h2>
        {data.next_actions.length > 0 ? <ul>{data.next_actions.map((action, index) =>
          <li key={`${action.kind}-${index}`}>{diagnostic(action.text)}</li>
        )}</ul> : <p>{t("Basic setup is complete. You can start a project.")}</p>}
        {data.questions.length > 0 && <details>
          <summary>{t("Information to collect in the first chat")}</summary>
          <ul>{data.questions.map(question => <li key={question.id}>{diagnostic(question.text)}</li>)}</ul>
        </details>}
      </section>
      <div className="onboarding-roles">
        {data.roles.map(role => <section className="onboarding-panel" key={role.role}>
          <h2>{diagnostic(role.title)}</h2>
          <p className="muted">{t(roleStates[role.status] || role.status)}</p>
          {role.first_reply && <details><summary>{t("First introduction")}</summary><p className="role-reply">{role.first_reply}</p></details>}
          {role.thread_id && <dl><dt>{t("Chat ID")}</dt><dd>{role.thread_id}</dd><dt>{t("Host")}</dt><dd>{role.host_id}</dd></dl>}
          {role.status === 'creating' && <p>{t("Verify the chat was created in the host app before recording it.")}</p>}
        </section>)}
      </div>
      <section className="onboarding-panel">
        <h2>{t("My Printer & Materials")}</h2>
        <p>{data.device_card?.model || t("Printer model unconfirmed")} · {diagnostic(data.device?.message) || t("Connection check pending")}</p>
        <p>{data.inventory?.state === 'online' ? t("Loaded inventory with {0} spool records.", data.inventory.items.length) : t("Inventory pending.")}</p>
        <button className="text-link" onClick={() => onNavigate('device')}>{t("View printer, loaded filament, and inventory")}<ArrowRight size={16}/></button>
      </section>
      <section className="onboarding-panel">
        <h2>{t("Shared Documents")}</h2>
        <div className="onboarding-documents">{data.shared_documents.filter(row => row.sha256).map(row =>
          <button className="text-link" key={row.name} onClick={() => openDocument(row)}>{row.path}<ArrowRight size={16}/></button>
        )}</div>
        <p className="muted onboarding-path">{data.workspace}</p>
      </section>
    </>}
    {copyText && <label className="field">{t("Copy to setup chat")}<textarea readOnly value={copyText} rows={6} onFocus={event => event.target.select()}/></label>}
  </div>;
}
