import React, {useRef, useState} from 'react';
import {ArrowRight, Check, Copy} from 'lucide-react';
import {diagnostic, t} from './i18n';
import {requestId, requestJson} from './request-json';

export default function ProjectIdea({onCreated, onBusy}) {
  const [name, setName] = useState('');
  const [purpose, setPurpose] = useState('');
  const [note, setNote] = useState('');
  const [kind, setKind] = useState('functional');
  const [copied, setCopied] = useState(false);
  const [fallback, setFallback] = useState(false);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const saveId = useRef(null);
  const topLevel = window.top === window.self;
  const prompt = t("Start a PrintLab project named {0}.\nIntended use: {1}\nDimensions, materials, or references: {2}\nRead AGENTS.md in the current PrintLab workspace and check whether a matching project exists. Use printlab new for new projects. Record the project ID, brief, and assignments in Review/team.md, then continue with shape, CAD, and previews from the confirmed stage. Save a handoff with printlab handoff. Confirm each print job separately.", name.trim() || t('Untitled project'), purpose.trim() || t('Help me define it'), note.trim() || t('To discuss'));

  async function copy() {
    try {
      await navigator.clipboard.writeText(prompt);
      setCopied(true);
    } catch {
      setFallback(true);
    }
  }

  async function create(event) {
    event.preventDefault();
    if (savingRef.current || !name.trim() || !topLevel) return;
    savingRef.current = true;
    setSaving(true);
    onBusy(true);
    setError('');
    try {
      saveId.current ??= requestId();
      const session = await requestJson('/api/prepared/session');
      const project = await requestJson('/api/projects', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-PrintLab-CSRF': session.csrf_token},
        body: JSON.stringify({
          request_id: saveId.current,
          name: name.trim(), kind, summary: purpose.trim(),
          brief: [purpose.trim(), note.trim()].filter(Boolean).join('\n\n'),
        }),
      });
      if (!/^P\d{3,}$/.test(project.id)) throw new TypeError();
      onCreated(project.id);
    } catch (cause) {
      setError(cause instanceof TypeError
        ? t('Save could not be confirmed. Retry this brief or check Projects.')
        : diagnostic(cause.message));
    } finally {
      savingRef.current = false;
      setSaving(false);
      onBusy(false);
    }
  }

  return <form className="idea-form" onSubmit={create} onChange={() => {setCopied(false); setError('')}}>
    <p className="modal-intro">{topLevel
      ? t('Save your idea as a local project. You can add measurements and files later.')
      : t('Copy this brief into your project chat, or open PrintLab directly to create a project.')}</p>
    <label className="field">{t('What do you want to make?')}
      <input data-initial-focus required maxLength={120} value={name} disabled={saving}
        onChange={event => setName(event.target.value)} placeholder={t('Headphone hook')}/>
    </label>
    {topLevel && <fieldset className="idea-kind" disabled={saving}>
      <legend>{t('Design type')}</legend>
      {[['functional', t('Functional')], ['sculpture', t('Decorative')]].map(([value, title]) =>
        <label key={value}><input type="radio" name="kind" value={value} checked={kind === value}
          onChange={() => setKind(value)}/>{title}</label>)}
    </fieldset>}
    <label className="field">{t('What should it do?')}
      <textarea maxLength={2000} value={purpose} disabled={saving} onChange={event => setPurpose(event.target.value)}
        rows={2} placeholder={t('How will you use it? Where will it go? What load will it carry?')}/>
    </label>
    <label className="field">{t('Known dimensions or references')}
      <textarea maxLength={4000} value={note} disabled={saving} onChange={event => setNote(event.target.value)}
        rows={2} placeholder={t('Measurements, materials, or reference links')}/>
    </label>
    {fallback && <label className="field">{t('Copy this text into your chat')}
      <textarea readOnly value={prompt} rows={5} onFocus={event => event.target.select()}/>
    </label>}
    {error && <p role="alert" className="inline-error">{error}</p>}
    <div className="idea-actions">
      <button type="button" className="button secondary" disabled={!name.trim() || saving} onClick={copy}>
        {copied ? <Check size={16}/> : <Copy size={16}/>}
        {copied ? t('Copied. Paste into chat') : t('Copy project brief')}
      </button>
      {topLevel && <button className="button primary" type="submit" disabled={!name.trim() || saving}>
        {saving ? t('Creating…') : t('Create project')}<ArrowRight size={16}/>
      </button>}
    </div>
  </form>;
}
