import styles from "./files.module.css";

type IconSpec = {
  glyph: string;
  colorClass: string;
};

const ICONS: Record<string, IconSpec> = {
  py: { glyph: "py", colorClass: "iconPython" },
  pine: { glyph: "pn", colorClass: "iconPine" },
  csv: { glyph: "csv", colorClass: "iconData" },
  parquet: { glyph: "pq", colorClass: "iconData" },
  json: { glyph: "{}", colorClass: "iconData" },
  md: { glyph: "md", colorClass: "iconDoc" },
  txt: { glyph: "tx", colorClass: "iconDoc" },
  png: { glyph: "img", colorClass: "iconImage" },
  jpg: { glyph: "img", colorClass: "iconImage" },
  jpeg: { glyph: "img", colorClass: "iconImage" },
  gif: { glyph: "img", colorClass: "iconImage" },
  webp: { glyph: "img", colorClass: "iconImage" },
  sh: { glyph: "sh", colorClass: "iconShell" },
  yml: { glyph: "yml", colorClass: "iconConfig" },
  yaml: { glyph: "yml", colorClass: "iconConfig" },
  toml: { glyph: "tml", colorClass: "iconConfig" },
  ipynb: { glyph: "nb", colorClass: "iconPython" },
};

const DEFAULT_ICON: IconSpec = { glyph: "··", colorClass: "iconDefault" };

export function extensionOf(path: string): string {
  const name = path.split("/").pop() ?? path;
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot + 1).toLowerCase() : "";
}

type Props = {
  path: string;
};

export function FileIcon({ path }: Props) {
  const spec = ICONS[extensionOf(path)] ?? DEFAULT_ICON;
  return (
    <span className={`${styles.fileIcon} ${styles[spec.colorClass]}`} aria-hidden="true">
      {spec.glyph}
    </span>
  );
}

export function FolderIcon({ isOpen }: { isOpen: boolean }) {
  return (
    <span className={styles.folderIcon} aria-hidden="true">
      {isOpen ? "▾" : "▸"}
    </span>
  );
}
