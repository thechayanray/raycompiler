import type { DataFile } from "../types";

export interface DetectedDataFileRef {
  rawRef: string;
  basename: string;
  targetName: string;
}

const DATASET_EXT_RE =
  /\.(csv|tsv|json|jsonl|ndjson|txt|xlsx|xls|parquet|feather|xml|yaml|yml|ini|cfg|conf|dat|db|sqlite|sqlite3|png|jpg|jpeg|gif|webp|bmp|svg|tif|tiff|ico|avif|pdf|docx|pptx|pkl|pickle|npy|npz|mat|lex|log)$/i;

const IMAGE_EXT_RE = /\.(png|jpg|jpeg|gif|webp|bmp|svg|tif|tiff|ico|avif)$/i;

export function isImageFileName(name: string): boolean {
  return IMAGE_EXT_RE.test(name.trim());
}

export function getDataFileImagePreviewSrc(file: DataFile): string | null {
  if (file.content.startsWith("data:image/")) {
    return file.content;
  }
  if (/\.svg$/i.test(file.name.trim()) && file.content.trim()) {
    return `data:image/svg+xml;utf8,${encodeURIComponent(file.content)}`;
  }
  return null;
}

export function dataFileBasename(rawPath: string): string {
  const parts = rawPath.replace(/\\/g, "/").replace(/\/+$/, "").split("/");
  return parts[parts.length - 1] || rawPath;
}

export function resolveTargetDataFileName(rawPath: string): string {
  const normalized = rawPath.trim().replace(/\\/g, "/").replace(/^\.\//, "");
  // Absolute or Windows drive paths map cleanly to basename in sandbox workdir
  if (/^[A-Za-z]:\//.test(normalized) || normalized.startsWith("/")) {
    return dataFileBasename(normalized);
  }
  if (normalized.includes("..")) {
    return dataFileBasename(normalized);
  }
  return normalized.replace(/^\/+/, "") || dataFileBasename(normalized);
}

function isIgnorableRef(raw: string): boolean {
  const trimmed = raw.trim();
  if (!trimmed || trimmed === ":memory:") return true;
  if (/^(https?|ftp|s3|gs|data|file):\/\//i.test(trimmed)) return true;
  if (trimmed.startsWith("/dev/") || trimmed.startsWith("/proc/")) return true;
  if (trimmed.includes("{") || trimmed.includes("$")) return true;
  return !DATASET_EXT_RE.test(trimmed);
}

/**
 * Scan source code for references to local dataset/data files not yet attached
 * in workspace dataFiles, so the user can upload them from their device before running.
 */
export function extractMissingDataFiles(
  language: string,
  code: string,
  existingFiles: DataFile[]
): DetectedDataFileRef[] {
  const src = code || "";
  const candidates: string[] = [];

  const collectMatches = (regex: RegExp, groupIdx = 2, skipWriteMode = false) => {
    for (const m of src.matchAll(regex)) {
      const pathVal = (m[groupIdx] ?? "").trim();
      if (!pathVal || isIgnorableRef(pathVal)) continue;
      if (skipWriteMode) {
        const modeVal = (m[groupIdx + 1] ?? "").toLowerCase();
        if (modeVal && (modeVal.includes("w") || modeVal.includes("a") || modeVal.includes("x"))) {
          continue;
        }
      }
      candidates.push(pathVal);
    }
  };

  if (language === "python") {
    collectMatches(
      /\b(?:pd|pandas)\.(?:read_csv|read_excel|read_json|read_table|read_parquet|read_feather|read_pickle)\s*\(\s*[rRuU]?(['"])([^'"]+)\1/g
    );
    collectMatches(
      /\b(?:np|numpy)\.(?:loadtxt|genfromtxt|load)\s*\(\s*[rRuU]?(['"])([^'"]+)\1/g
    );
    collectMatches(
      /\bopen\s*\(\s*[rRuU]?(['"])([^'"]+)\1(?:\s*,\s*(?:mode\s*=\s*)?['"]([rwa+btUx]+)['"])?/g,
      2,
      true
    );
    collectMatches(/\bPath\s*\(\s*[rRuU]?(['"])([^'"]+)\1\s*\)\.(?:read_text|read_bytes|open)\s*\(/g);
    collectMatches(
      /\b(?:Image\.open|cv2\.imread|mpimg\.imread|plt\.imread|matplotlib\.image\.imread|imageio\.(?:v3\.)?imread|iio\.imread|skimage\.io\.imread|io\.imread|read_image|load_img|sqlite3\.connect|loadmat|yaml\.safe_load)\s*\(\s*[rRuU]?(['"])([^'"]+)\1/g
    );
  } else if (language === "javascript" || language === "typescript") {
    collectMatches(
      /\b(?:fs|fsPromises|promises)?\.?(?:readFileSync|readFile|createReadStream|loadImage)\s*\(\s*(['"`])([^'"`]+)\1/g
    );
  } else if (language === "html") {
    collectMatches(/<(?:img|source|image|link)\b[^>]+(?:src|href)\s*=\s*(['"])([^'"]+)\1/gi);
  } else if (language === "java") {
    collectMatches(
      /\b(?:new\s+(?:File|FileReader|FileInputStream)|Path\.of|Paths\.get)\s*\(\s*(['"])([^'"]+)\1/g
    );
  } else if (language === "cpp" || language === "c") {
    collectMatches(
      /\bfopen\s*\(\s*(['"])([^'"]+)\1\s*,\s*['"]([rwa+b]+)['"]/g,
      2,
      true
    );
    collectMatches(/\b(?:ifstream|fstream)\s+[A-Za-z_][A-Za-z0-9_]*\s*\(\s*(['"])([^'"]+)\1/g);
    collectMatches(/\.\s*open\s*\(\s*(['"])([^'"]+)\1/g);
  } else if (language === "go") {
    collectMatches(/\bos\.(?:ReadFile|Open)\s*\(\s*(['"`])([^'"`]+)\1/g);
  } else if (language === "php") {
    collectMatches(/\b(?:file_get_contents|file|fopen|simplexml_load_file)\s*\(\s*(['"])([^'"]+)\1/g);
  } else if (language === "ruby") {
    collectMatches(/\b(?:File|IO|CSV)\.(?:read|readlines|open|foreach)\s*\(\s*(['"])([^'"]+)\1/g);
  }

  const existingNames = new Set(existingFiles.map((f) => f.name.toLowerCase()));
  const existingBasenames = new Set(
    existingFiles.map((f) => dataFileBasename(f.name).toLowerCase())
  );

  const seenTarget = new Set<string>();
  const missing: DetectedDataFileRef[] = [];
  for (const rawRef of candidates) {
    const basename = dataFileBasename(rawRef);
    const targetName = resolveTargetDataFileName(rawRef);
    if (
      existingNames.has(targetName.toLowerCase()) ||
      existingBasenames.has(basename.toLowerCase())
    ) {
      continue;
    }
    if (seenTarget.has(targetName.toLowerCase())) continue;
    seenTarget.add(targetName.toLowerCase());
    missing.push({ rawRef, basename, targetName });
  }
  return missing;
}

export const MAX_DATA_FILE_BYTES = 3_000_000;

export function mergeDataFiles(existing: DataFile[], incoming: DataFile[]): DataFile[] {
  const incomingLower = new Set(incoming.map((f) => f.name.toLowerCase()));
  const kept = existing.filter((f) => !incomingLower.has(f.name.toLowerCase()));
  return [...kept, ...incoming].slice(0, 25);
}

export function readBrowserDataFile(
  file: File,
  targetName?: string
): Promise<DataFile & { isText: boolean; isImage: boolean }> {
  return new Promise((resolve, reject) => {
    if (file.size > MAX_DATA_FILE_BYTES) {
      reject(new Error(`File '${file.name}' exceeds 3 MB limit.`));
      return;
    }
    const resolvedName = (targetName || file.name).trim() || file.name;
    const isImage =
      file.type.startsWith("image/") || isImageFileName(resolvedName) || isImageFileName(file.name);
    const isSvg = /\.svg$/i.test(resolvedName) || file.type === "image/svg+xml";
    const isText =
      isSvg ||
      (!isImage &&
        (file.type.startsWith("text/") ||
          /\.(txt|csv|tsv|json|jsonl|ndjson|yaml|yml|xml|md|lex|dat|ini|cfg|conf|sql|log)$/i.test(
            resolvedName
          )));
    const reader = new FileReader();
    reader.onload = () => {
      const content = typeof reader.result === "string" ? reader.result : "";
      resolve({ name: resolvedName, content, isText, isImage });
    };
    reader.onerror = () => {
      reject(new Error(`Could not read '${file.name}' from device.`));
    };
    if (isText) reader.readAsText(file);
    else reader.readAsDataURL(file);
  });
}
