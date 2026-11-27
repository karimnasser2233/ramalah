'use client';
import { useState } from 'react';

// /terminal — Ramalah's web terminal on Karim's laptop.
// A command box that runs PowerShell on the laptop (via /api/terminal)
// and shows the output here. This is the window the cloud assistant
// uses to do hands-on work itself: run .bats, read logs, fix files,
// restart services — without Karim copy-pasting commands.
// Local only (localhost:3000), every command is logged to terminal.log,
// destructive commands are refused by the API.
export default function TerminalPage() {
  const [command, setCommand] = useState('');
  const [busy, setBusy] = useState(false);
  const [output, setOutput] = useState('');
  const [history, setHistory] = useState([]);

  const run = async (cmd) => {
    const c = (cmd ?? command).trim();
    if (!c || busy) return;
    setBusy(true);
    setOutput('');
    try {
      const r = await fetch('/api/terminal', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ command: c }),
      });
      const d = await r.json();
      const text = [
        `$ ${c}`,
        `exit=${d.exitCode ?? '?'}`,
        d.stdout || '',
        d.stderr || '',
        d.error ? `ERROR: ${d.error}` : '',
      ]
        .filter((x) => x !== '')
        .join('\n');
      setOutput(text);
      setHistory((h) => [c, ...h.filter((x) => x !== c)].slice(0, 10));
      setCommand('');
    } catch {
      setOutput(`$ ${c}\nexit=?\nERROR: could not reach /api/terminal`);
    }
    setBusy(false);
  };

  return (
    <main style={{ padding: 20, maxWidth: 900, margin: '0 auto', fontFamily: 'system-ui, sans-serif' }}>
      <h1 style={{ fontSize: 22 }}>Terminal — نافذة أوامر رمالة</h1>
      <p style={{ opacity: 0.75, fontSize: 14 }}>
        أوامر PowerShell بتتنفذ على اللابتوب نفسه، والنتيجة بترجع هنا. محلي فقط — كل أمر بيتسجل في
        terminal.log، والأوامر المدمّرة مرفوضة.
      </p>
      <div style={{ display: 'flex', gap: 8 }}>
        <input
          value={command}
          onChange={(e) => setCommand(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') run();
          }}
          placeholder="اكتب الأمر هنا… مثال: .\calls\zaky-call-out.bat 01112016057 &quot;تجربة مكالمة&quot;"
          aria-label="Command"
          style={{
            flex: 1,
            padding: '10px 12px',
            fontSize: 15,
            fontFamily: 'ui-monospace, monospace',
            background: 'var(--hatch-widget-surface)',
            color: 'var(--hatch-widget-text)',
            border: '1px solid var(--hatch-widget-border)',
            borderRadius: 8,
          }}
        />
        <button
          onClick={() => run()}
          disabled={busy || !command.trim()}
          style={{
            padding: '10px 18px',
            fontSize: 15,
            borderRadius: 8,
            border: '1px solid var(--hatch-widget-border)',
            background: 'var(--hatch-widget-accent)',
            color: 'var(--hatch-widget-on-accent)',
            cursor: busy ? 'wait' : 'pointer',
          }}
        >
          {busy ? '…' : '▶ Run'}
        </button>
      </div>
      {history.length > 0 && (
        <div style={{ marginTop: 12, fontSize: 13 }}>
          <span style={{ opacity: 0.6 }}>السجل: </span>
          {history.map((h) => (
            <button
              key={h}
              onClick={() => run(h)}
              style={{
                margin: '2px 4px 2px 0',
                padding: '3px 8px',
                fontSize: 12,
                fontFamily: 'ui-monospace, monospace',
                borderRadius: 6,
                border: '1px solid var(--hatch-widget-border)',
                background: 'var(--hatch-widget-surface-muted)',
                color: 'var(--hatch-widget-text)',
                cursor: 'pointer',
              }}
            >
              {h.length > 60 ? h.slice(0, 60) + '…' : h}
            </button>
          ))}
        </div>
      )}
      <pre
        style={{
          marginTop: 16,
          padding: 14,
          minHeight: 200,
          whiteSpace: 'pre-wrap',
          wordBreak: 'break-word',
          fontSize: 13,
          fontFamily: 'ui-monospace, monospace',
          background: 'var(--hatch-widget-surface-muted)',
          color: 'var(--hatch-widget-text)',
          border: '1px solid var(--hatch-widget-border)',
          borderRadius: 8,
        }}
      >
        {output || 'النتيجة هتظهر هنا…'}
      </pre>
      <p style={{ fontSize: 13, opacity: 0.6 }}>
        <a href="/dashboard">← رجوع للداشبورد</a>
      </p>
    </main>
  );
}
