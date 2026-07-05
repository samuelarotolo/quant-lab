"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AuthGuard } from "@/components/auth/AuthGuard";
import {
  createCopilotAnalysis,
  fetchCopilotAnalyses,
  fetchCopilotAnalysis,
  fetchTradeLogs,
  setTradeLogMapping,
  uploadTradeLog,
} from "@/lib/api";
import type {
  CopilotAnalysis,
  CopilotReport,
  MonteCarloResult,
  PercentileSet,
  TradeLogSummary,
  TradeLogUploadResponse,
} from "@/lib/types";
import styles from "./copilot.module.css";

const MAPPING_FIELDS: { field: string; label: string; required: boolean }[] = [
  { field: "ts", label: "entry time", required: true },
  { field: "pnl", label: "net P&L", required: true },
  { field: "exit_ts", label: "exit time", required: false },
  { field: "symbol", label: "symbol", required: false },
  { field: "side", label: "side", required: false },
  { field: "size", label: "size", required: false },
  { field: "fees", label: "fees", required: false },
];

const DEFAULT_RULESET = {
  name: "50k Topstep-style eval",
  account_size: 50000,
  eval_fee: 165,
  profit_target: 3000,
  max_daily_loss: 1000,
  trailing_max_drawdown: 2000,
  min_trading_days: 2,
  max_days: 120,
  profit_split: 0.9,
  funded_horizon_days: 120,
};

const POLL_MS = 2500;

const money = (v: number | null | undefined): string =>
  v === null || v === undefined
    ? "—"
    : `${v < 0 ? "-" : ""}$${Math.abs(v).toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
const pct = (v: number | null | undefined): string =>
  v === null || v === undefined ? "—" : `${(v * 100).toFixed(1)}%`;
const num = (v: number | null | undefined, digits = 2): string =>
  v === null || v === undefined ? "—" : v.toFixed(digits);

function PercentileRow({
  label,
  p,
  fmt,
}: {
  label: string;
  p: PercentileSet;
  fmt: (v: number) => string;
}) {
  return (
    <div className={styles.pctRow}>
      <span className={styles.pctLabel}>{label}</span>
      <span>p5 {fmt(p.p5)}</span>
      <span>p25 {fmt(p.p25)}</span>
      <span className={styles.pctMedian}>p50 {fmt(p.p50)}</span>
      <span>p75 {fmt(p.p75)}</span>
      <span>p95 {fmt(p.p95)}</span>
    </div>
  );
}

function McCard({ title, mc }: { title: string; mc: MonteCarloResult }) {
  return (
    <div className={styles.card}>
      <h3 className={styles.cardTitle}>{title}</h3>
      <p className={styles.cardMeta}>
        {mc.method} · {mc.n_sims.toLocaleString()} paths ·{" "}
        <strong>{pct(mc.frac_profitable)}</strong> of paths profitable
      </p>
      <PercentileRow label="total P&L" p={mc.total_pnl} fmt={money} />
      <PercentileRow label="max drawdown" p={mc.max_drawdown} fmt={money} />
    </div>
  );
}

function ReportView({ report }: { report: CopilotReport }) {
  const m = report.metrics;
  const prop = report.prop_firm;
  const regimes = report.regimes;
  return (
    <div className={styles.report}>
      <div className={styles.gradeRow}>
        <div className={styles.gradeCard} data-letter={report.grade.letter}>
          <span className={styles.gradeLetter}>{report.grade.letter}</span>
          <span className={styles.gradeScore}>{report.grade.score}/100</span>
        </div>
        <div className={styles.subscores}>
          {Object.entries(report.grade.subscores).map(([name, value]) => (
            <div key={name} className={styles.subscore}>
              <span className={styles.subscoreLabel}>{name}</span>
              <div className={styles.subscoreTrack}>
                <div className={styles.subscoreFill} style={{ width: `${Math.round(value)}%` }} />
              </div>
              <span className={styles.subscoreValue}>{Math.round(value)}</span>
            </div>
          ))}
        </div>
      </div>
      {report.grade.notes.length > 0 && (
        <ul className={styles.notes}>
          {report.grade.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}

      <div className={styles.metricsGrid}>
        {[
          ["trades", String(m.n_trades ?? "—")],
          ["span", `${m.span_days ?? "—"}d`],
          ["total P&L", money(m.total_pnl)],
          ["win rate", pct(m.win_rate)],
          ["profit factor", num(m.profit_factor)],
          ["expectancy", money(m.expectancy)],
          ["max drawdown", money(m.max_drawdown)],
          ["daily Sharpe (ann.)", num(m.daily_sharpe_annualized)],
          ["recovery factor", num(m.recovery_factor)],
          ["worst day", money(m.worst_day)],
        ].map(([label, value]) => (
          <div key={label} className={styles.metric}>
            <span className={styles.metricValue}>{value}</span>
            <span className={styles.metricLabel}>{label}</span>
          </div>
        ))}
      </div>

      <div className={styles.cards}>
        <McCard title="Monte Carlo — plain" mc={report.monte_carlo.plain} />
        <McCard title="Monte Carlo — regime-aware" mc={report.monte_carlo.regime_aware} />

        <div className={styles.card}>
          <h3 className={styles.cardTitle}>Prop-firm eval — {String(prop.ruleset.name)}</h3>
          <div className={styles.propStats}>
            <div className={styles.propStat}>
              <span className={styles.propValue}>{pct(prop.p_pass)}</span>
              <span className={styles.metricLabel}>P(pass)</span>
            </div>
            <div className={styles.propStat}>
              <span className={styles.propValue}>{pct(prop.p_bust)}</span>
              <span className={styles.metricLabel}>P(bust)</span>
            </div>
            <div className={styles.propStat}>
              <span className={styles.propValue}>
                {prop.days_to_pass ? `${Math.round(prop.days_to_pass.p50)}d` : "—"}
              </span>
              <span className={styles.metricLabel}>median days to pass</span>
            </div>
            <div className={styles.propStat}>
              <span className={styles.propValue}>{money(prop.expected_payout_given_pass)}</span>
              <span className={styles.metricLabel}>E[payout | pass]</span>
            </div>
            <div className={styles.propStat} data-positive={prop.ev_per_attempt > 0}>
              <span className={styles.propValue}>{money(prop.ev_per_attempt)}</span>
              <span className={styles.metricLabel}>EV per attempt</span>
            </div>
          </div>
          {prop.days_to_pass && (
            <PercentileRow
              label="days to pass"
              p={prop.days_to_pass}
              fmt={(v) => `${Math.round(v)}d`}
            />
          )}
          <ul className={styles.caveats}>
            {prop.caveats.map((caveat) => (
              <li key={caveat}>{caveat}</li>
            ))}
          </ul>
        </div>

        <div className={styles.card}>
          <h3 className={styles.cardTitle}>
            Regimes{regimes?.reference_symbol ? ` (ref ${regimes.reference_symbol})` : ""}
          </h3>
          {regimes?.error && <p className={styles.cardMeta}>{regimes.error}</p>}
          {regimes?.by_regime && (
            <table className={styles.table}>
              <thead>
                <tr>
                  <th>regime</th>
                  <th>trades</th>
                  <th>total</th>
                  <th>win rate</th>
                  <th>expectancy</th>
                  <th>PF</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(regimes.by_regime).map(([name, s]) => (
                  <tr key={name}>
                    <td>{name}</td>
                    <td>{s.n_trades}</td>
                    <td>{money(s.total_pnl)}</td>
                    <td>{pct(s.win_rate)}</td>
                    <td>{money(s.expectancy)}</td>
                    <td>{num(s.profit_factor)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div className={styles.card}>
          <h3 className={styles.cardTitle}>Feature correlations vs P&L</h3>
          <table className={styles.table}>
            <thead>
              <tr>
                <th>feature</th>
                <th>pearson r</th>
                <th>p-value</th>
              </tr>
            </thead>
            <tbody>
              {report.correlations.map((c) => (
                <tr key={c.feature} data-significant={c.p_value < 0.05}>
                  <td>{c.feature}</td>
                  <td>{c.pearson_r.toFixed(3)}</td>
                  <td>{c.p_value < 0.001 ? "<0.001" : c.p_value.toFixed(3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <p className={styles.seedNote}>
        seed {report.seed} · {report.n_sims.toLocaleString()} sims — rerun with the same seed
        reproduces these numbers exactly
      </p>
    </div>
  );
}

function Copilot() {
  const [logs, setLogs] = useState<TradeLogSummary[]>([]);
  const [selectedLog, setSelectedLog] = useState<TradeLogSummary | null>(null);
  const [uploadInfo, setUploadInfo] = useState<TradeLogUploadResponse | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [analyses, setAnalyses] = useState<CopilotAnalysis[]>([]);
  const [active, setActive] = useState<CopilotAnalysis | null>(null);
  const [ruleset, setRuleset] = useState<Record<string, number | string>>(DEFAULT_RULESET);
  const [seed, setSeed] = useState(42);
  const [error, setError] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const loadLogs = useCallback(async () => {
    try {
      setLogs(await fetchTradeLogs());
    } catch {
      setError("Failed to load trade logs.");
    }
  }, []);

  useEffect(() => {
    void loadLogs();
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [loadLogs]);

  const selectLog = useCallback(async (log: TradeLogSummary) => {
    setSelectedLog(log);
    setUploadInfo(null);
    setActive(null);
    setMapping(log.column_mapping ?? {});
    try {
      setAnalyses(await fetchCopilotAnalyses(log.id));
    } catch {
      setAnalyses([]);
    }
  }, []);

  const handleUpload = async (file: File) => {
    setIsBusy(true);
    setError(null);
    try {
      const uploaded = await uploadTradeLog(file);
      setUploadInfo(uploaded);
      setSelectedLog(uploaded);
      setMapping(uploaded.suggested_mapping);
      setAnalyses([]);
      setActive(null);
      await loadLogs();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setIsBusy(false);
    }
  };

  const handleSaveMapping = async () => {
    if (!selectedLog) return;
    setIsBusy(true);
    setError(null);
    try {
      const updated = await setTradeLogMapping(selectedLog.id, mapping);
      setSelectedLog(updated);
      await loadLogs();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Mapping failed.");
    } finally {
      setIsBusy(false);
    }
  };

  const pollAnalysis = useCallback((analysisId: string) => {
    if (pollRef.current) clearInterval(pollRef.current);
    pollRef.current = setInterval(() => {
      fetchCopilotAnalysis(analysisId)
        .then((fresh) => {
          setActive(fresh);
          if (fresh.status === "succeeded" || fresh.status === "failed") {
            if (pollRef.current) clearInterval(pollRef.current);
          }
        })
        .catch(() => {});
    }, POLL_MS);
  }, []);

  const handleRun = async () => {
    if (!selectedLog) return;
    setIsBusy(true);
    setError(null);
    try {
      const created = await createCopilotAnalysis(selectedLog.id, {
        seed,
        ruleset,
      });
      setActive(created);
      setAnalyses((prev) => [created, ...prev]);
      pollAnalysis(created.id);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to start the analysis.");
    } finally {
      setIsBusy(false);
    }
  };

  const openAnalysis = async (analysis: CopilotAnalysis) => {
    try {
      const full = await fetchCopilotAnalysis(analysis.id);
      setActive(full);
      if (full.status === "queued" || full.status === "running") pollAnalysis(full.id);
    } catch {
      setError("Failed to load the analysis.");
    }
  };

  const availableColumns: string[] =
    uploadInfo?.columns ?? ((selectedLog?.meta?.raw_columns as string[] | undefined) ?? []);

  return (
    <div className={styles.page}>
      <header className={styles.topbar}>
        <div>
          <Link href="/projects" className={styles.backLink}>
            ◂ projects
          </Link>
          <span className={styles.pageTitle}>copilot — strategy validation</span>
        </div>
        <button
          type="button"
          className={styles.uploadButton}
          onClick={() => fileRef.current?.click()}
          disabled={isBusy}
        >
          ⬆ upload trade log (CSV)
        </button>
        <input
          ref={fileRef}
          type="file"
          accept=".csv,text/csv"
          hidden
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) void handleUpload(file);
            event.target.value = "";
          }}
        />
      </header>

      {error && (
        <p className={styles.errorBanner} role="alert">
          {error}
        </p>
      )}

      <div className={styles.body}>
        <aside className={styles.sidebar}>
          <h2 className={styles.sidebarTitle}>trade logs</h2>
          {logs.length === 0 && <p className={styles.emptyNote}>none yet — upload a CSV</p>}
          <ul className={styles.logList}>
            {logs.map((log) => (
              <li key={log.id}>
                <button
                  type="button"
                  className={styles.logItem}
                  data-active={selectedLog?.id === log.id}
                  onClick={() => void selectLog(log)}
                >
                  <span className={styles.logName}>{log.name}</span>
                  <span className={styles.logMeta}>
                    {log.is_mapped ? `${log.row_count} trades` : "needs mapping"}
                  </span>
                </button>
              </li>
            ))}
          </ul>

          {selectedLog?.is_mapped && analyses.length > 0 && (
            <>
              <h2 className={styles.sidebarTitle}>analyses</h2>
              <ul className={styles.logList}>
                {analyses.map((analysis) => (
                  <li key={analysis.id}>
                    <button
                      type="button"
                      className={styles.logItem}
                      data-active={active?.id === analysis.id}
                      onClick={() => void openAnalysis(analysis)}
                    >
                      <span className={styles.logName}>
                        seed {analysis.seed} · {analysis.status}
                      </span>
                      <span className={styles.logMeta}>
                        {new Date(analysis.created_at).toLocaleString(undefined, {
                          month: "short",
                          day: "numeric",
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </aside>

        <main className={styles.main}>
          {!selectedLog && (
            <div className={styles.placeholder}>
              <p className={styles.placeholderTitle}>Upload a trade log to grade it</p>
              <p className={styles.placeholderBody}>
                CSV with one row per trade. You&apos;ll map the columns, then Copilot grades the
                strategy, tags market regimes, runs Monte Carlo, and simulates prop-firm evals.
              </p>
            </div>
          )}

          {selectedLog && !selectedLog.is_mapped && (
            <section className={styles.section}>
              <h2 className={styles.sectionTitle}>map columns — {selectedLog.name}</h2>
              <div className={styles.mappingGrid}>
                {MAPPING_FIELDS.map(({ field, label, required }) => (
                  <label key={field} className={styles.mappingRow}>
                    <span className={styles.mappingLabel}>
                      {label}
                      {required && <span className={styles.required}> *</span>}
                    </span>
                    <select
                      className={styles.mappingSelect}
                      value={mapping[field] ?? ""}
                      onChange={(event) =>
                        setMapping((prev) => {
                          const next = { ...prev };
                          if (event.target.value) next[field] = event.target.value;
                          else delete next[field];
                          return next;
                        })
                      }
                    >
                      <option value="">—</option>
                      {availableColumns.map((column) => (
                        <option key={column} value={column}>
                          {column}
                        </option>
                      ))}
                    </select>
                  </label>
                ))}
              </div>
              {uploadInfo && uploadInfo.sample.length > 0 && (
                <div className={styles.sampleWrap}>
                  <table className={styles.table}>
                    <thead>
                      <tr>
                        {uploadInfo.columns.map((column) => (
                          <th key={column}>{column}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {uploadInfo.sample.map((row, index) => (
                        <tr key={index}>
                          {uploadInfo.columns.map((column) => (
                            <td key={column}>{row[column]}</td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <button
                type="button"
                className={styles.primaryButton}
                onClick={() => void handleSaveMapping()}
                disabled={isBusy || !mapping.ts || !mapping.pnl}
              >
                save mapping
              </button>
            </section>
          )}

          {selectedLog?.is_mapped && (
            <section className={styles.section}>
              <h2 className={styles.sectionTitle}>
                {selectedLog.name} · {selectedLog.row_count} trades
              </h2>
              <div className={styles.runForm}>
                {Object.entries(DEFAULT_RULESET).map(([key, defaultValue]) =>
                  key === "name" ? null : (
                    <label key={key} className={styles.runField}>
                      <span>{key.replaceAll("_", " ")}</span>
                      <input
                        type="number"
                        step={key === "profit_split" ? 0.05 : 1}
                        value={Number(ruleset[key] ?? defaultValue)}
                        onChange={(event) =>
                          setRuleset((prev) => ({ ...prev, [key]: Number(event.target.value) }))
                        }
                      />
                    </label>
                  ),
                )}
                <label className={styles.runField}>
                  <span>seed</span>
                  <input
                    type="number"
                    value={seed}
                    onChange={(event) => setSeed(Number(event.target.value))}
                  />
                </label>
                <button
                  type="button"
                  className={styles.primaryButton}
                  onClick={() => void handleRun()}
                  disabled={isBusy || active?.status === "running" || active?.status === "queued"}
                >
                  ▶ run analysis
                </button>
              </div>

              {active && (active.status === "queued" || active.status === "running") && (
                <p className={styles.running}>
                  analysis {active.status} — Monte Carlo in the sandbox…
                </p>
              )}
              {active?.status === "failed" && (
                <p className={styles.errorBanner} role="alert">
                  analysis failed: {active.error}
                </p>
              )}
              {active?.status === "succeeded" && active.result && (
                <ReportView report={active.result} />
              )}
            </section>
          )}
        </main>
      </div>
    </div>
  );
}

export default function CopilotPage() {
  return (
    <AuthGuard>
      <Copilot />
    </AuthGuard>
  );
}
