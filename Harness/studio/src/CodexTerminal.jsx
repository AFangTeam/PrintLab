import React, {useEffect, useRef, useState} from 'react';
import {ArrowRight, History, LogIn, RefreshCw, Square, SquareTerminal, X} from 'lucide-react';
// The production Rollup build drops a local variable in xterm 6's ESM
// requestMode(). The CommonJS distribution handles Codex's DECRQM probe.
import {Terminal} from '@xterm/xterm/lib/xterm.js';
import {FitAddon} from '@xterm/addon-fit';
import {t} from './i18n';
import {hasCodexTerminal} from './desktop';
import '@xterm/xterm/css/xterm.css';
import './codex.css';

const messages = {
  checking: 'Checking Codex sign-in…',
  'signed-out': 'Sign in through your browser, then return here to work in your PrintLab workspace.',
  'other-login': 'Codex is using another sign-in method. Signing in with ChatGPT will switch the account used by the local Codex CLI.',
  signing: 'Complete sign-in in your browser. The terminal will open here when you finish.',
  connected: 'Signed in to Codex with ChatGPT.',
  running: 'Codex is using this PrintLab workspace.',
  missing: 'The bundled Codex CLI is missing. Reinstall the standalone PrintLab app.',
  'login-failed': 'ChatGPT sign-in did not complete. You can try again.',
  'terminal-failed': 'Codex exited with an error. Check the terminal output.',
  ended: 'The Codex session ended.',
  busy: 'A Codex operation is already running.',
  failed: 'Could not check Codex. Check your installation and try again.',
};

function Draft({task, onDismiss, onInsert}) {
  if (!task) return null;
  let prompt;
  if (task.kind === 'project') {
    prompt = t('Continue PrintLab project {0}. Read AGENTS.md and run ./Harness/bin/printlab context {0}. Review the brief and latest handoff, then ask about missing requirements before modeling. Save a handoff when finished. Do not start a print.', task.id);
  } else if (task.kind === 'device') {
    prompt = t('Help me connect Bambuddy to PrintLab. Read AGENTS.md and docs/BAMBUDDY_SETUP.md. Check the configured address and explain how to save a read-only key locally. Keep credentials out of chat. Ask before changing settings or contacting a printer. Do not start a print.');
  } else {
    prompt = t('Help me finish setup in this PrintLab workspace. Read AGENTS.md and run ./Harness/bin/printlab onboarding status. Explain what is missing and ask before connecting a printer, changing permissions or creating chats. Do not start a print.');
  }
  return <section className="codex-draft" aria-label={t('Suggested prompt')}>
    <div>
      <strong>{t('Suggested prompt')}</strong>
      <p>{prompt}</p>
    </div>
    {onInsert && <button className="button secondary" onClick={() => onInsert(prompt)}>
      {t('Insert prompt')}<ArrowRight size={16}/>
    </button>}
    <button className="icon-button" aria-label={t('Dismiss prompt')} onClick={onDismiss}><X size={18}/></button>
  </section>;
}

function NativeTerminal({visible, task, onDismiss, onActivity}) {
  const [state, setState] = useState('checking');
  const [id] = useState(() => crypto.randomUUID());
  const host = useRef(null);
  const terminal = useRef(null);
  const bridge = window.webkit.messageHandlers.printlabCodex;
  const running = state === 'running';
  const signing = state === 'signing';
  const connected = state === 'connected' || state === 'ended' || state === 'terminal-failed';
  const canLogin = ['signed-out', 'other-login', 'login-failed'].includes(state);
  const showTerminal = running || state === 'terminal-failed';

  function send(action, data = {}) {
    bridge.postMessage({id, action, ...data});
  }

  function start(action) {
    const view = terminal.current;
    view.reset();
    view.clear();
    setState(action === 'status' ? 'checking' : action === 'login' ? 'signing' : 'running');
    send(action, {cols: view.cols, rows: view.rows});
  }

  useEffect(() => {
    const view = new Terminal({
      fontFamily: 'Menlo, Consolas, monospace',
      fontSize: 13,
      cursorBlink: true,
      scrollback: 1500,
      theme: {background: '#151a17', foreground: '#e3ebe3', cursor: '#d0e6cf'},
    });
    const fit = new FitAddon();
    view.loadAddon(fit);
    view.open(host.current);
    terminal.current = view;
    const input = view.onData(data => {
      for (const chunk of data.match(/.{1,2000}/gsu) || []) send('input', {data: chunk});
    });
    const size = view.onResize(value => send('resize', value));
    const observer = new ResizeObserver(() => {
      // Hidden routes retain the last usable dimensions and scrollback.
      if (host.current?.clientWidth && host.current?.clientHeight) fit.fit();
    });
    observer.observe(host.current);
    function receive({detail}) {
      if (detail?.id !== id) return;
      if (detail.type === 'output') {
        view.write(Uint8Array.from(atob(detail.data), char => char.charCodeAt(0)));
      } else if (detail.type === 'result') {
        if (detail.action === 'login' && detail.state === 'connected') start('terminal');
        else if (detail.state === 'stopped') start('status');
        else setState(detail.state);
      }
    }
    window.addEventListener('printlab:codex', receive);
    start('status');
    return () => {
      window.removeEventListener('printlab:codex', receive);
      send('stop');
      observer.disconnect();
      input.dispose();
      size.dispose();
      view.dispose();
      terminal.current = null;
    };
  }, []);

  useEffect(() => {
    onActivity(running || signing);
    if (visible && running) terminal.current?.focus();
  }, [visible, running, signing, onActivity]);

  function insert(prompt) {
    // Only a user click inserts a single line. Enter and approval choices
    // always belong to the person at the terminal.
    terminal.current.paste(prompt.replace(/[\u0000-\u001f\u007f-\u009f]/g, ' '));
    terminal.current.focus();
    onDismiss();
  }

  const status = <p role="status">{t(messages[state] || messages.failed)}</p>;
  const open = <button className="button primary" onClick={() => start('terminal')}>
    <SquareTerminal size={17}/>{t('Open Codex terminal')}
  </button>;
  return <>
    <header className="page-heading codex-header">
      <div><h1>{t('Codex Terminal')}</h1>{showTerminal && status}</div>
      {running && <button className="button secondary" onClick={() => send('stop')}>
        <Square size={14}/>{t('End session')}
      </button>}
      {state === 'terminal-failed' && open}
    </header>
    <Draft task={task} onDismiss={onDismiss} onInsert={running ? insert : null}/>
    {!showTerminal && <div className="codex-welcome">
      <SquareTerminal size={42} strokeWidth={1.45} aria-hidden="true"/>
      <h2>{connected ? t('Your workspace is ready') : signing ? t('Waiting for ChatGPT') : t('Use Codex in PrintLab')}</h2>
      {status}
      <div className="codex-actions">
        {connected && <>
          {open}
          <button className="button secondary" onClick={() => start('resume')}>
            <History size={16}/>{t('Resume a session')}
          </button>
        </>}
        {canLogin && <button className="button primary" onClick={() => start('login')}>
          <LogIn size={17}/>{t('Sign in with ChatGPT')}
        </button>}
        {signing && <button className="button secondary" onClick={() => send('stop')}>{t('Cancel sign-in')}</button>}
        {!connected && !signing && state !== 'checking' &&
          <button className="button secondary" onClick={() => start('status')}>
            <RefreshCw size={16}/>{t('Check again')}
          </button>}
      </div>
      <p className="codex-note">{t('Codex can read and edit your project files according to your approval settings. Printing requires separate confirmation.')}</p>
    </div>}
    <div className="codex-screen" hidden={!showTerminal} aria-label={t('Codex Terminal')} ref={host}/>
  </>;
}

export default function CodexTerminal(props) {
  return <section className="codex-page">
    {hasCodexTerminal ? <NativeTerminal {...props}/> : <>
      <header className="page-heading"><h1>{t('Codex Terminal')}</h1></header>
      <p>{t('Open the PrintLab macOS app to use the Codex terminal.')}</p>
    </>}
  </section>;
}
