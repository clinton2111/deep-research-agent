'use client';

import { useEffect, useState, type FormEvent } from 'react';
import { useTheme } from 'next-themes';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { ThinkingOrb } from 'thinking-orbs';

const API_URL = (process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');

const STEPS = [
  { id: 'cache_lookup', label: 'Cache lookup' },
  { id: 'research', label: 'Web research' },
  { id: 'extract', label: 'Source extraction' },
  { id: 'synthesis', label: 'Report synthesis' },
  { id: 'quality_control', label: 'Quality check' },
  { id: 'rewrite_prompt', label: 'Improve prompt' },
  { id: 'safety_check', label: 'Safety check' },
  { id: 'cache_store', label: 'Cache report' },
  { id: 'save_file', label: 'Save file' },
  { id: 'email_report', label: 'Send email' },
  { id: 'handle_error', label: 'Handle error' },
] as const;

type NodeName = (typeof STEPS)[number]['id'];

const ORB_STATES = {
  cache_lookup: 'connecting',
  research: 'searching',
  extract: 'searching',
  synthesis: 'composing',
  quality_control: 'solving',
  rewrite_prompt: 'weaving',
  safety_check: 'solving',
  cache_store: 'connecting',
  save_file: 'shaping',
  email_report: 'connecting',
  handle_error: 'working',
} as const satisfies Record<NodeName, string>;

type NodeStatus = 'pending' | 'running' | 'completed' | 'failed' | 'skipped';
type NodeProgress = { status: NodeStatus; runs: number };

type ResearchResponse = {
  status: 'completed' | 'failed' | 'blocked';
  report: { title: string; content: string } | null;
  error: string | null;
  cache_status: string | null;
  email_status: string | null;
};

type StreamEvent =
  | { type: 'node'; node: string; status: 'running' | 'completed' | 'failed' }
  | { type: 'result'; data: ResearchResponse };

function initialProgress(): Record<NodeName, NodeProgress> {
  return Object.fromEntries(STEPS.map(({ id }) => [id, { status: 'pending', runs: 0 }])) as Record<
    NodeName,
    NodeProgress
  >;
}

function isNodeName(value: string): value is NodeName {
  return STEPS.some(({ id }) => id === value);
}

function statusLabel(status: NodeStatus): string {
  return {
    pending: 'Waiting',
    running: 'Running',
    completed: 'Done',
    failed: 'Failed',
    skipped: 'Skipped',
  }[status];
}

export default function Home() {
  const { theme, setTheme } = useTheme();
  const [themeMounted, setThemeMounted] = useState(false);
  const [question, setQuestion] = useState('');
  const [bypassCache, setBypassCache] = useState(false);
  const [sendEmail, setSendEmail] = useState(true);
  const [isProcessing, setIsProcessing] = useState(false);
  const [progress, setProgress] = useState(initialProgress);
  const [result, setResult] = useState<ResearchResponse | null>(null);
  const [connectionError, setConnectionError] = useState<string | null>(null);

  useEffect(() => setThemeMounted(true), []);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const submittedQuestion = question.trim();
    if (!submittedQuestion || isProcessing) return;

    setIsProcessing(true);
    setResult(null);
    setConnectionError(null);
    setProgress(initialProgress());

    let receivedResult = false;

    try {
      const response = await fetch(`${API_URL}/research/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question: submittedQuestion,
          bypass_cache: bypassCache,
          send_email: sendEmail,
        }),
      });

      if (!response.ok) {
        throw new Error(`The API returned HTTP ${response.status}.`);
      }
      if (!response.body) {
        throw new Error('The API did not return a progress stream.');
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      function readEvent(line: string) {
        const update = JSON.parse(line) as StreamEvent;

        if (update.type === 'node' && isNodeName(update.node)) {
          const node = update.node;
          setProgress((current) => {
            const previous = current[node];
            return {
              ...current,
              [node]: {
                status: update.status,
                runs: previous.runs + (update.status === 'running' ? 1 : 0),
              },
            };
          });
        }

        if (update.type === 'result') {
          receivedResult = true;
          setResult(update.data);
          setProgress(
            (current) =>
              Object.fromEntries(
                STEPS.map(({ id }) => [
                  id,
                  current[id].status === 'pending' ? { ...current[id], status: 'skipped' } : current[id],
                ]),
              ) as Record<NodeName, NodeProgress>,
          );
        }
      }

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() ?? '';
        for (const line of lines) {
          if (line.trim()) readEvent(line);
        }
      }

      buffer += decoder.decode();
      if (buffer.trim()) readEvent(buffer);
      if (!receivedResult) {
        throw new Error('The connection closed before the report was returned.');
      }
    } catch (error) {
      setConnectionError(error instanceof Error ? error.message : 'The request could not finish.');
      setProgress(
        (current) =>
          Object.fromEntries(
            STEPS.map(({ id }) => [
              id,
              current[id].status === 'running' ? { ...current[id], status: 'failed' } : current[id],
            ]),
          ) as Record<NodeName, NodeProgress>,
      );
    } finally {
      setIsProcessing(false);
    }
  }

  function downloadReport() {
    if (!result?.report) return;

    const content = `# ${result.report.title}\n\n${result.report.content}\n`;
    const url = URL.createObjectURL(new Blob([content], { type: 'text/markdown;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'research-report.md';
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const runStatus = isProcessing
    ? 'Researching'
    : connectionError
      ? 'Connection error'
      : result?.status === 'completed'
        ? 'Complete'
        : result?.status === 'blocked'
          ? 'Blocked'
          : result?.status === 'failed'
            ? 'Failed'
            : 'Ready';
  const activeStep = STEPS.find(({ id }) => progress[id].status === 'running');
  const finishedSteps = STEPS.filter(
    ({ id }) => progress[id].status !== 'pending' && progress[id].status !== 'running',
  ).length;
  const progressPercent = result ? 100 : (finishedSteps / STEPS.length) * 100;

  return (
    <div>
      <header className="site-header">
        <div className="header-inner">
          <div className="brand" aria-label="Deep Research Agent">
            <span className="brand-mark" aria-hidden="true">
              <span />
              <span />
              <span />
              <span />
            </span>
            <span>Deep Research</span>
          </div>
          <button
            className="theme-toggle"
            type="button"
            onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
            disabled={!themeMounted}
            aria-label={themeMounted ? `Switch to ${theme === 'dark' ? 'light' : 'dark'} mode` : 'Toggle color theme'}
            title={themeMounted ? `Switch to ${theme === 'dark' ? 'light' : 'dark'} mode` : 'Toggle color theme'}
          >
            {themeMounted && theme === 'light' ? (
              <svg aria-hidden="true" viewBox="0 0 20 20" fill="none">
                <path
                  d="M16.4 13.2A7 7 0 0 1 6.8 3.6 7 7 0 1 0 16.4 13.2Z"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinejoin="round"
                />
              </svg>
            ) : (
              <svg aria-hidden="true" viewBox="0 0 20 20" fill="none">
                <circle cx="10" cy="10" r="3.25" stroke="currentColor" strokeWidth="1.5" />
                <path
                  d="M10 1.75v2M10 16.25v2M18.25 10h-2M3.75 10h-2M15.83 4.17l-1.41 1.41M5.58 14.42l-1.41 1.41M15.83 15.83l-1.41-1.41M5.58 5.58 4.17 4.17"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinecap="round"
                />
              </svg>
            )}
          </button>
        </div>
      </header>

      <div className="workspace-grid">
        <aside className="research-sidebar" aria-label="Research settings">
          <div className="sidebar-heading">
            <h1>Research</h1>
            <p>Configure your research query.</p>
          </div>

          <form className="research-form" onSubmit={handleSubmit} aria-busy={isProcessing}>
            <label className="field-label" htmlFor="research-question">
              Your question
            </label>
            <textarea
              id="research-question"
              name="question"
              rows={3}
              placeholder="What would you like to research?"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              readOnly={isProcessing}
              aria-readonly={isProcessing}
              required
            />
            <div className="question-actions">
              <p className="options-heading">Options</p>
              <div className="question-options">
                <div className="form-option">
                  <input
                    id="bypass-cache"
                    type="checkbox"
                    checked={bypassCache}
                    onChange={(event) => setBypassCache(event.target.checked)}
                    disabled={isProcessing}
                  />
                  <label className="option-copy" htmlFor="bypass-cache">
                    <span>Bypass cache</span>
                    <small>Run a fresh web search.</small>
                  </label>
                </div>
                <div className="form-option">
                  <input
                    id="send-email"
                    type="checkbox"
                    checked={sendEmail}
                    onChange={(event) => setSendEmail(event.target.checked)}
                    disabled={isProcessing}
                  />
                  <label className="option-copy" htmlFor="send-email">
                    <span>Email me the report</span>
                    <small>Send the completed report.</small>
                  </label>
                </div>
              </div>
              <button type="submit" disabled={isProcessing || !question.trim()}>
                {isProcessing ? 'Researching…' : 'Start research'}
                {!isProcessing && (
                  <svg aria-hidden="true" viewBox="0 0 16 16" fill="none">
                    <path
                      d="M3.5 12.5 12.5 3.5M5 3.5h7.5V11"
                      stroke="currentColor"
                      strokeWidth="1.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  </svg>
                )}
              </button>
            </div>
          </form>

          <p className="footnote">Reports are saved automatically.</p>
        </aside>

        <main className="report-panel">
          <div className="output-heading">
            <h2>Research report</h2>
            {result?.report && (
              <button className="download-button" type="button" onClick={downloadReport}>
                <svg aria-hidden="true" viewBox="0 0 16 16" fill="none">
                  <path
                    d="M8 2.5v7m0 0 2.5-2.5M8 9.5 5.5 7M3 11.5v2h10v-2"
                    stroke="currentColor"
                    strokeWidth="1.4"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
                Export .md
              </button>
            )}
          </div>

          {connectionError && (
            <div className="notice" role="alert">
              {connectionError} Check that the API is running and reachable.
            </div>
          )}

          {result?.error && (
            <div className="notice" role="alert">
              {result.error}
            </div>
          )}

          {result?.report ? (
            <article className="report-card">
              <div className={`report-state ${result.status}`}>
                <span className="state-dot" aria-hidden="true" />
                {result.status === 'completed' ? 'Research complete' : 'Report available'}
              </div>
              <h3>{result.report.title}</h3>
              <div className="report-body">
                <ReactMarkdown
                  remarkPlugins={[remarkGfm]}
                  components={{
                    a: ({ href, children }) => (
                      <a href={href} target="_blank" rel="noopener noreferrer">
                        {children}
                      </a>
                    ),
                  }}
                >
                  {result.report.content}
                </ReactMarkdown>
              </div>
            </article>
          ) : !result && !connectionError ? (
            <div className="empty-report" aria-live="polite">
              {isProcessing && (
                <div className="processing-orb">
                  <ThinkingOrb
                    state={activeStep ? ORB_STATES[activeStep.id] : 'working'}
                    size={64}
                    theme="auto"
                    aria-label="Research in progress"
                  />
                </div>
              )}
              <p>
                {isProcessing
                  ? activeStep
                    ? `${activeStep.label} is running.`
                    : 'Starting research…'
                  : 'Your report will appear here.'}
              </p>
              <span>{isProcessing ? 'Follow the live agent steps.' : 'Ask a question to begin.'}</span>
            </div>
          ) : null}
        </main>

        <aside className="execution-sidebar" aria-label="Agent execution">
          <div className="sidebar-heading">
            <h2>Agent execution</h2>
            <p aria-live="polite">
              {isProcessing
                ? activeStep
                  ? `${activeStep.label} is running`
                  : 'Research in progress'
                : result
                  ? `Execution ${runStatus.toLowerCase()}`
                  : connectionError
                    ? 'Connection error'
                    : 'Ready to start'}
            </p>
          </div>
          <div
            className={`execution-progress ${connectionError ? 'connection-error' : (result?.status ?? '')}`}
            role="progressbar"
            aria-label="Agent progress"
            aria-valuenow={Math.round(progressPercent)}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <span style={{ width: `${progressPercent}%` }} />
          </div>
          <ol className="step-list">
            {STEPS.map(({ id, label }) => {
              const node = progress[id];
              return (
                <li className={`step step-${node.status}`} key={id}>
                  <span className="step-icon" aria-hidden="true">
                    {node.status === 'completed' ? (
                      <svg viewBox="0 0 16 16" fill="none">
                        <path
                          d="m3.5 8 3 3 6-6"
                          stroke="currentColor"
                          strokeWidth="1.6"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        />
                      </svg>
                    ) : node.status === 'failed' ? (
                      <svg viewBox="0 0 16 16" fill="none">
                        <path
                          d="M8 3.25v5.25M8 11.75h.01"
                          stroke="currentColor"
                          strokeWidth="1.7"
                          strokeLinecap="round"
                        />
                      </svg>
                    ) : node.status === 'skipped' ? (
                      <svg viewBox="0 0 16 16" fill="none">
                        <path d="M4 8h8" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                      </svg>
                    ) : (
                      ''
                    )}
                  </span>
                  <span className="step-name">{label}</span>
                  {node.runs > 1 && <span className="step-runs">×{node.runs}</span>}
                  <span className="step-status">{statusLabel(node.status)}</span>
                </li>
              );
            })}
          </ol>
          <div className="execution-meta">
            <h3>Report status</h3>
            <dl>
              <div>
                <dt>Cache</dt>
                <dd>{result?.cache_status ?? 'Pending'}</dd>
              </div>
              <div>
                <dt>File</dt>
                <dd>{result?.report ? 'Saved' : result ? 'Not saved' : 'Pending'}</dd>
              </div>
              <div>
                <dt>Email</dt>
                <dd>{result?.email_status ?? (sendEmail ? 'Pending' : 'Off')}</dd>
              </div>
            </dl>
          </div>
        </aside>
      </div>
    </div>
  );
}
