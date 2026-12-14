import { useMemo, useState } from "react";
import { CheckCircle2, Code2, Download, Loader2, Package, Search, X } from "lucide-react";
import { installAllPackages, installPackage } from "../api";
import { getTechStyle } from "../techColors";
import type { LanguageSpec, LibraryPackage, PackagesResponse } from "../types";
import { LanguageLogo } from "./LanguageLogo";

interface LibrariesModalProps {
  isOpen: boolean;
  language: LanguageSpec;
  packagesState: PackagesResponse | null;
  onClose: () => void;
  onPackagesUpdated: (next: PackagesResponse) => void;
  onInsertSnippet?: (snippet: string, pkgName: string) => void;
}

const CUSTOM_PLACEHOLDERS: Record<string, string> = {
  html: "Web module or npm package (e.g. chart.js, bootstrap, gsap, alpinejs)...",
  javascript: "npm package name (e.g. axios, zod, lodash, npm install dayjs)...",
  typescript: "npm package name (e.g. axios, zod, lodash, npm install dayjs)...",
  ruby: "Ruby gem name (e.g. httparty, nokogiri, gem install sinatra)...",
  java: "Maven library or coordinate (e.g. gson, guava, org.jsoup:jsoup)...",
  cpp: "C++ header library or GitHub owner/repo (e.g. nlohmann/json, eigen, doctest)...",
  c: "C header library or GitHub owner/repo (e.g. uthash, stb, klib, acutest)...",
  go: "Go module path or alias (e.g. uuid, testify, github.com/google/uuid)...",
  php: "Composer package or alias (e.g. uuid, carbon, symfony/yaml)...",
  python: "Package or corpus name (e.g. sympy, vader_lexicon, stopwords, pip install rich)...",
};

export function LibrariesModal({
  isOpen,
  language,
  packagesState,
  onClose,
  onPackagesUpdated,
  onInsertSnippet,
}: LibrariesModalProps) {
  const [search, setSearch] = useState("");
  const [customPackage, setCustomPackage] = useState("");
  const [installingPkg, setInstallingPkg] = useState<string | null>(null);
  const [loadingAll, setLoadingAll] = useState(false);
  const [statusMessage, setStatusMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const packages = packagesState?.packages ?? [];
  const supportsInstall = packagesState?.supports_install ?? false;
  const unloadedCount = useMemo(
    () => packages.filter((pkg) => !pkg.builtin && !pkg.installed).length,
    [packages]
  );
  const style = getTechStyle(language.id);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return packages;
    return packages.filter(
      (pkg) =>
        pkg.name.toLowerCase().includes(q) ||
        pkg.package.toLowerCase().includes(q) ||
        pkg.category.toLowerCase().includes(q) ||
        pkg.description.toLowerCase().includes(q)
    );
  }, [packages, search]);

  if (!isOpen) return null;

  const handleInstall = async (pkgName: string) => {
    const clean = pkgName.trim();
    if (!clean || installingPkg || loadingAll) return;
    setInstallingPkg(clean);
    setStatusMessage(null);
    try {
      const updated = await installPackage(language.id, clean);
      onPackagesUpdated(updated);
      setStatusMessage({
        ok: true,
        text: updated.message ?? `Loaded '${clean}' successfully.`,
      });
      setCustomPackage("");
    } catch (err) {
      setStatusMessage({
        ok: false,
        text: err instanceof Error ? err.message : `Could not load '${clean}'.`,
      });
    } finally {
      setInstallingPkg(null);
    }
  };

  const handleLoadAll = async () => {
    if (!supportsInstall || loadingAll || installingPkg) return;
    setLoadingAll(true);
    setStatusMessage(null);
    try {
      const updated = await installAllPackages(language.id);
      onPackagesUpdated(updated);
      setStatusMessage({
        ok: true,
        text: updated.message ?? `Loaded all ${language.name} libraries and modules.`,
      });
    } catch (err) {
      setStatusMessage({
        ok: false,
        text: err instanceof Error ? err.message : `Could not load all ${language.name} libraries.`,
      });
    } finally {
      setLoadingAll(false);
    }
  };

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={`${language.name} libraries`}
      onClick={onClose}
    >
      <div className="libraries-modal" onClick={(e) => e.stopPropagation()}>
        <div className="profile-modal-header">
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <LanguageLogo languageId={language.id} size={26} />
            <div>
              <h2 style={{ margin: 0, fontSize: "1.1rem", fontWeight: 700 }}>
                {language.name} Libraries &amp; Modules
              </h2>
              <div style={{ fontSize: "0.78rem", color: style.accent }}>
                {language.id === "html"
                  ? "Browse Web APIs, download npm web modules, or insert <script>/<link> tags"
                  : "Browse loaded libraries or download any package on demand"}
              </div>
            </div>
          </div>
          <button
            type="button"
            className="arrow-nav-btn"
            onClick={onClose}
            aria-label="Close libraries dialog"
          >
            <X size={16} />
          </button>
        </div>

        {statusMessage && (
          <div
            className={statusMessage.ok ? "lib-status-ok" : "profile-error"}
          >
            {statusMessage.text}
          </div>
        )}

        <div className="lib-controls-row">
          <div className="search-box" style={{ maxWidth: "none" }}>
            <Search size={15} color="var(--text-muted)" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={`Search ${language.name} libraries...`}
            />
          </div>

          {supportsInstall && (
            <form
              className="lib-custom-form"
              onSubmit={(e) => {
                e.preventDefault();
                void handleInstall(customPackage);
              }}
            >
              <input
                type="text"
                className="lib-custom-input"
                value={customPackage}
                onChange={(e) => setCustomPackage(e.target.value)}
                placeholder={
                  CUSTOM_PLACEHOLDERS[language.id] ??
                  "Enter library or package name..."
                }
              />
              <button
                type="submit"
                className="btn btn-primary"
                disabled={!customPackage.trim() || installingPkg !== null || loadingAll}
              >
                {installingPkg === customPackage.trim() ? (
                  <Loader2 size={14} className="spin" />
                ) : (
                  <Download size={14} />
                )}
                Load Library
              </button>
              {unloadedCount > 0 && (
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={loadingAll || installingPkg !== null}
                  onClick={() => void handleLoadAll()}
                  title={`Download & load all ${unloadedCount} remaining ${language.name} libraries`}
                >
                  {loadingAll ? (
                    <Loader2 size={14} className="spin" />
                  ) : (
                    <Download size={14} />
                  )}
                  {loadingAll ? "Loading All..." : `Load All (${unloadedCount})`}
                </button>
              )}
            </form>
          )}
          {packagesState && !supportsInstall && (
            <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
              {language.name} uses its built-in standard runtime libraries and host tools.
            </div>
          )}
          {!packagesState && (
            <div style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: "0.82rem", color: "var(--text-secondary)" }}>
              <Loader2 size={14} className="spin" />
              Loading {language.name} libraries catalog...
            </div>
          )}
        </div>

        <div className="libraries-list">
          {filtered.map((pkg: LibraryPackage) => {
            const isBusy = installingPkg === pkg.package;
            return (
              <div key={`${pkg.category}-${pkg.package}`} className="library-row">
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <Package size={14} color={style.accent} />
                    <strong style={{ fontSize: "0.92rem" }}>{pkg.name}</strong>
                    <span className="mini-tag" style={{ color: style.accent, borderColor: style.border }}>
                      {pkg.category}
                    </span>
                  </div>
                  <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)", marginTop: 4 }}>
                    {pkg.description}
                  </div>
                </div>

                <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
                  {pkg.snippet && onInsertSnippet && (
                    <button
                      type="button"
                      className="btn btn-secondary"
                      title={`Insert ${pkg.name} tag into HTML`}
                      onClick={() => {
                        onInsertSnippet(pkg.snippet!, pkg.name);
                        setStatusMessage({
                          ok: true,
                          text: `Inserted ${pkg.name} tag into your HTML editor.`,
                        });
                      }}
                    >
                      <Code2 size={14} />
                      Insert Tag
                    </button>
                  )}
                  {pkg.installed ? (
                    <span className="tech-tag tech-tag-emerald">
                      <CheckCircle2 size={13} />
                      {pkg.builtin ? "Built-in" : "Loaded"}
                    </span>
                  ) : supportsInstall ? (
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={installingPkg !== null || loadingAll}
                      onClick={() => void handleInstall(pkg.package)}
                    >
                      {isBusy ? <Loader2 size={14} className="spin" /> : <Download size={14} />}
                      {isBusy ? "Loading..." : "Download"}
                    </button>
                  ) : (
                    <span className="badge badge-neutral">Available on Host</span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
