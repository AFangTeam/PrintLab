import {t as tr} from './i18n.js';
import React, { useState } from 'react';
export default function CopyAgent({ text }) {
  const [state, set] = useState('');
  return (
    <>
      <button
        className="text-link"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(text);
            set("已复制");
            setTimeout(() => set(''), 2200);
          } catch {
            set('手动复制');
          }
        }}
      >
        {tr(state) || tr("复制给 Agent")}
      </button>
      {state === '手动复制' && <textarea readOnly onFocus={(e) => e.target.select()} value={text} />}
    </>
  );
}
