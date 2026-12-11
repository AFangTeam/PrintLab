import React, {useEffect, useRef, useState} from 'react';
import {ExternalLink} from 'lucide-react';
import {Terminal} from '@xterm/xterm';
import {FitAddon} from '@xterm/addon-fit';
import {t} from './i18n';
import '@xterm/xterm/css/xterm.css';
import './codex.css';

const messages = {
  checking: 'Checking Codex sign-in…',
  'signed-out': 'Codex will open your browser to sign in. Return here when you finish.',
  signing: 'Complete sign-in in your browser.',
  connected: 'Signed in to Codex with ChatGPT.',
  running: 'Codex is using this PrintLab workspace.',
  missing: 'Install the Codex CLI or use the standalone PrintLab app.',
  'login-failed': 'ChatGPT sign-in did not complete. You can try again.',
  'terminal-failed': 'Codex exited with an error. Check the terminal output.',
  ended: 'The Codex session ended.',
  busy: 'A Codex operation is already running.',
  failed: 'Could not start Codex.',
};

export function hasCodexTerminal() {
  return window.printlabCodex === true && !!window.webkit?.messageHandlers?.printlabCodex;
}

function NativeTerminal() {
  const [state, setState] = useState('checking');
  const [id] = useState(() => crypto.randomUUID());
  const host = useRef(null);
  const terminal = useRef(null);
  const bridge = window.webkit.messageHandlers.printlabCodex;

  function send(action, data = {}) {
    bridge.postMessage({id, action, ...data});
  }

  function start(action) {
    const current = terminal.current;
    if (action === 'login' || action === 'terminal') {
      current.clear();
      current.focus();
    }
    setState({status: 'checking', login: 'signing', terminal: 'running'}[action]);
    send(action, {cols: current.cols, rows: current.rows});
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
    fit.fit();
    const input = view.onData(data => {
      for (const chunk of data.match(/.{1,2000}/gsu) || []) send('input', {data: chunk});
    });
    const size = view.onResize(value => send('resize', value));
    const observer = new ResizeObserver(() => fit.fit());
    observer.observe(host.current);
    function receive({detail}) {
      if (detail.id !== id) return;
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

  const active = state === 'signing' || state === 'running';
  return <>
    <div className="codex-actions">
      <p role="status">{t(messages[state] || messages.failed)}</p>
      {active ? <button className="button secondary" onClick={() => send('stop')}>{t('End session')}</button>
      : state === 'missing' ? <a className="button secondary" href="https://developers.openai.com/codex/cli/"
        target="_blank" rel="noreferrer">{t('Install Codex')}<ExternalLink size={16}/></a>
      : state === 'connected' || state === 'ended' || state === 'terminal-failed'
        ? <button className="button primary" onClick={() => start('terminal')}>{t('Open Codex terminal')}</button>
        : <button className="button primary" disabled={state === 'checking'}
            onClick={() => start('login')}>{t('Sign in with ChatGPT')}</button>}
    </div>
    <div className="codex-screen" aria-label={t('Codex Terminal')} ref={host}/>
  </>;
}

export default function CodexTerminal() {
  return <section className="codex-page">
    <header className="page-heading"><div><h1>{t('Codex Terminal')}</h1></div></header>
    {hasCodexTerminal() ? <NativeTerminal/> : <p>{t('Open the PrintLab macOS app to use the Codex terminal.')}</p>}
  </section>;
}
