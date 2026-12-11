import {t} from './i18n';
import React, {useRef, useState} from 'react';
import {ExternalLink, Trash2} from 'lucide-react';
import {requestJson} from './request-json';

export default function DeleteProject({project, onDeleted}) {
  const dialog = useRef(null);
  const submitting = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  if (window.top !== window.self) {
    return <a className="button secondary" href={location.href} target="_blank" rel="noopener noreferrer">{t("\n      Open in browser to delete project")}<ExternalLink size={16}/>
    </a>;
  }

  async function confirmDeletion() {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      const session = await requestJson('/api/prepared/session');
      const result = await requestJson(`/api/projects/${encodeURIComponent(project.id)}`, {
        method: 'DELETE',
        headers: {'Content-Type': 'application/json', 'X-PrintLab-CSRF': session.csrf_token},
        body: JSON.stringify({confirm_id: project.id}),
      });
      if (result.deleted !== true || result.project_id !== project.id) {
        throw new Error(t("Deletion could not be confirmed. Refresh Projects to check the result."));
      }
      dialog.current?.close();
      onDeleted(project);
    } catch (cause) {
      setError(cause instanceof TypeError ? t("Connection lost. Refresh Projects to check whether this project was deleted.") : cause.message);
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  return <>
    <button className="button secondary" onClick={() => {setError(''); dialog.current.showModal();}}>
      <Trash2 size={16}/>{t("Delete project\n    ")}</button>
    <dialog ref={dialog} className="modal delete-project-dialog" aria-labelledby="delete-project-title"
      aria-describedby="delete-project-scope" onCancel={event => {if (submitting.current) event.preventDefault();}}>
      <h2 id="delete-project-title">{t("Delete this project?")}</h2>
      <div id="delete-project-scope">
        <p className="delete-project-name"><strong>{project.name}</strong> · {project.id}</p>
        <p>{t("This permanently deletes the local project folder, including models, slices, and session records. It also removes prepared print jobs and shopping requirements for this project. This action is irreversible.")}</p>
      </div>
      {error && <p className="delete-project-error" role="alert">{error}</p>}
      <div className="delete-project-buttons">
        <button className="button secondary" autoFocus disabled={busy} onClick={() => dialog.current.close()}>{t("Cancel")}</button>
        <button className="button delete-project-confirm" disabled={busy} onClick={confirmDeletion}>
          {busy ? t("Deleting…") : t("Delete permanently")}
        </button>
      </div>
    </dialog>
  </>;
}
