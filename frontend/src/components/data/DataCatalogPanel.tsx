"use client";

import { useCallback, useEffect, useState } from "react";
import { evictDataset, fetchCatalog, fetchCatalogPreview, fetchDataProviders } from "@/lib/api";
import type { CatalogDataset, CatalogPreview, DataProvider } from "@/lib/types";
import styles from "./data.module.css";

type Props = {
  onClose: () => void;
};

function formatBytes(count: number): string {
  if (count >= 1_048_576) return `${(count / 1_048_576).toFixed(1)} MB`;
  if (count >= 1024) return `${(count / 1024).toFixed(1)} KB`;
  return `${count} B`;
}

function formatWhen(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Cached-dataset catalog: provider status, partition table, DuckDB preview. */
export function DataCatalogPanel({ onClose }: Props) {
  const [providers, setProviders] = useState<DataProvider[]>([]);
  const [datasets, setDatasets] = useState<CatalogDataset[]>([]);
  const [providerFilter, setProviderFilter] = useState("");
  const [schemaFilter, setSchemaFilter] = useState("");
  const [preview, setPreview] = useState<CatalogPreview | null>(null);
  const [isPreviewLoading, setIsPreviewLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmingId, setConfirmingId] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [providerList, catalog] = await Promise.all([
        fetchDataProviders(),
        fetchCatalog({
          provider: providerFilter || undefined,
          schema: schemaFilter || undefined,
        }),
      ]);
      setProviders(providerList);
      setDatasets(catalog);
      setError(null);
    } catch {
      setError("Failed to load the data catalog.");
    }
  }, [providerFilter, schemaFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  const handlePreview = async (dataset: CatalogDataset) => {
    setIsPreviewLoading(true);
    try {
      setPreview(await fetchCatalogPreview(dataset.id));
      setError(null);
    } catch {
      setError(`Failed to preview ${dataset.s3_key}.`);
    } finally {
      setIsPreviewLoading(false);
    }
  };

  const handleEvict = async (dataset: CatalogDataset) => {
    if (confirmingId !== dataset.id) {
      setConfirmingId(dataset.id);
      return;
    }
    setConfirmingId(null);
    try {
      await evictDataset(dataset.id);
      if (preview?.dataset.id === dataset.id) setPreview(null);
      await load();
    } catch {
      setError("Evict failed.");
    }
  };

  const schemas = [...new Set(datasets.map((d) => d.schema))].sort();

  return (
    <div className={styles.overlay} role="dialog" aria-label="Data catalog">
      <div className={styles.panel}>
        <header className={styles.header}>
          <span className={styles.title}>data catalog</span>
          <div className={styles.badges}>
            {providers.map((provider) => (
              <span
                key={provider.name}
                className={styles.providerBadge}
                data-configured={provider.configured}
                title={provider.configured ? provider.schemas.join(", ") : provider.hint}
              >
                {provider.name}
                {provider.requires_paid_key && <span aria-hidden="true"> $</span>}
              </span>
            ))}
          </div>
          <button type="button" className={styles.closeButton} onClick={onClose} aria-label="Close">
            ×
          </button>
        </header>

        {error && (
          <p className={styles.errorBanner} role="alert">
            {error}
          </p>
        )}

        <div className={styles.filters}>
          <select
            className={styles.filterSelect}
            value={providerFilter}
            onChange={(event) => setProviderFilter(event.target.value)}
            aria-label="Filter by provider"
          >
            <option value="">all providers</option>
            {providers.map((provider) => (
              <option key={provider.name} value={provider.name}>
                {provider.name}
              </option>
            ))}
          </select>
          <select
            className={styles.filterSelect}
            value={schemaFilter}
            onChange={(event) => setSchemaFilter(event.target.value)}
            aria-label="Filter by schema"
          >
            <option value="">all schemas</option>
            {schemas.map((schema) => (
              <option key={schema} value={schema}>
                {schema}
              </option>
            ))}
          </select>
          <span className={styles.partitionCount}>{datasets.length} partitions</span>
        </div>

        <div className={styles.body}>
          <div className={styles.tableWrap}>
            {datasets.length === 0 && (
              <p className={styles.emptyNote}>
                Nothing cached yet — fetch data via the agent or <code>ql.ohlcv(…)</code>.
              </p>
            )}
            {datasets.length > 0 && (
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th>provider</th>
                    <th>symbol</th>
                    <th>schema</th>
                    <th>gran</th>
                    <th>partition</th>
                    <th className={styles.num}>rows</th>
                    <th>fetched</th>
                    <th aria-label="actions" />
                  </tr>
                </thead>
                <tbody>
                  {datasets.map((dataset) => (
                    <tr key={dataset.id} data-active={preview?.dataset.id === dataset.id}>
                      <td>{dataset.provider}</td>
                      <td>{dataset.symbol}</td>
                      <td>{dataset.schema}</td>
                      <td>{dataset.granularity ?? "—"}</td>
                      <td>{dataset.partition_key}</td>
                      <td className={styles.num}>{dataset.row_count.toLocaleString()}</td>
                      <td>{formatWhen(dataset.fetched_at)}</td>
                      <td className={styles.rowActions}>
                        <button
                          type="button"
                          className={styles.rowButton}
                          onClick={() => void handlePreview(dataset)}
                        >
                          preview
                        </button>
                        <button
                          type="button"
                          className={styles.rowButtonDanger}
                          data-confirming={confirmingId === dataset.id}
                          onClick={() => void handleEvict(dataset)}
                          onBlur={() => setConfirmingId(null)}
                        >
                          {confirmingId === dataset.id ? "confirm" : "evict"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          <div className={styles.previewArea}>
            {isPreviewLoading && <p className={styles.emptyNote}>querying…</p>}
            {!preview && !isPreviewLoading && (
              <p className={styles.emptyNote}>Pick a partition to preview its first rows.</p>
            )}
            {preview && !isPreviewLoading && (
              <>
                <p className={styles.previewMeta}>
                  <code>{preview.dataset.s3_key}</code> · {preview.total_rows.toLocaleString()} rows
                  · {formatBytes(preview.size_bytes)} · showing {preview.rows.length}
                </p>
                <div className={styles.previewTableWrap}>
                  <table className={styles.table}>
                    <thead>
                      <tr>
                        {preview.columns.map((column) => (
                          <th key={column}>{column}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {preview.rows.map((row, index) => (
                        <tr key={index}>
                          {row.map((value, cellIndex) => (
                            <td key={cellIndex}>{value === null ? "∅" : String(value)}</td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
