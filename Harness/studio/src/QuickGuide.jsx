import React from 'react';
import {ArrowRight, ArrowUpRight} from 'lucide-react';
import {t} from './i18n';
import {hasCodexTerminal} from './desktop';

export default function QuickGuide({onNavigate, onIdea}) {
  const sections = [
    [t('Create a project'), t('Name your idea and save the brief. PrintLab assigns a project ID and keeps the design, files and handoffs together.'), t('New Idea'), onIdea],
    ...(hasCodexTerminal ? [[t('Work with Codex'), t('Sign in with ChatGPT in your browser. Return to PrintLab to open a terminal or resume a session. Use Continue in Codex on a project to prepare a prompt for that project.'), t('Codex Terminal'), () => onNavigate('codex')]] : []),
    [t('Connect a printer'), t('Bambuddy runs separately. You can create projects before connecting it. Open Devices for setup and connection details.'), t('Devices'), () => onNavigate('device')],
    [t('Review a prepared print'), t('Review the model revision, printer and filament. Confirm a clear plate and approve each job separately before printing.'), t('Prepared Prints'), () => onNavigate('prepared')],
  ];
  return <div className="guide-list">
    {sections.map(([title, text, label, action]) =>
      <section key={title}><h3>{title}</h3><p>{text}</p>
        <button className="text-link" onClick={action}>{label}<ArrowRight size={15}/></button>
      </section>)}
    <a className="text-link" href="https://github.com/AFangTeam/PrintLab/blob/main/docs/GETTING_STARTED.md"
       target="_blank" rel="noreferrer">{t('Full guide on GitHub')}<ArrowUpRight size={16}/></a>
  </div>;
}
