import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Editor from "@monaco-editor/react";
import {
  defineVibrantThemes,
  ensureMonacoReady,
  getMonacoThemeName,
  monaco,
  warmUpMonacoLanguage,
} from "../monacoSetup";
import {
  AlertTriangle,
  BarChart3,
  Bug,
  Check,
  ChevronDown,
  ChevronRight,
  Clock,
  Cloud,
  Copy,
  Download,
  Eraser,
  Eye,
  FileText,
  FolderOpen,
  Home,
  Image as ImageIcon,
  Layers,
  Loader2,
  Maximize2,
  Package,
  Play,
  Plus,
  RotateCcw,
  Save,
  Send,
  SlidersHorizontal,
  Sparkles,
  Square,
  TerminalSquare,
  Upload,
  Wand2,
  X,
  Zap,
} from "lucide-react";
import {
  API_BASE,
  analyzeCodeBugs,
  createProject,
  debugCodeWithAi,
  executeCode,
  fetchHealth,
  fetchPackages,
  installPackage,
  openExecutionStream,
  saveAccountWorkspace,
  updateProject,
  type ExecutionStreamHandle,
} from "../api";
import { getTechStyle } from "../techColors";
import type {
  AiDebugFixResponse,
  BugAnalysisResponse,
  CloudWorkspaceState,
  DataFile,
  ExecutionResult,
  LanguageSpec,
  PackagesResponse,
  Project,
  ProjectVisibility,
  PublicAccessMode,
  ThemeMode,
} from "../types";
import { LanguageLogo } from "./LanguageLogo";
import { LibrariesModal } from "./LibrariesModal";
import { TerminalOutput } from "./TerminalOutput";
import {
  extractInteractiveInputPrompts,
  type DetectedInputPrompt,
} from "../utils/inputPrompts";
import {
  extractMissingDataFiles,
  getDataFileImagePreviewSrc,
  isImageFileName,
  mergeDataFiles,
  readBrowserDataFile,
  resolveTargetDataFileName,
  type DetectedDataFileRef,
} from "../utils/dataFilePrompts";

ensureMonacoReady();

interface EditorWorkspaceProps {
  languages: LanguageSpec[];
  initialLanguageId: string;
  initialProjectTitle?: string;
  activeProject: Project | null;
  cloudDraft?: CloudWorkspaceState | null;
  isSignedIn?: boolean;
  theme: ThemeMode;
  onProjectSaved: (project: Project) => void;
  onCloudWorkspaceSynced?: (workspace: CloudWorkspaceState) => void;
  onBackHome: () => void;
  onOpenProjects: () => void;
}

function buildHtmlPreviewSrcDoc(rawHtml: string): string {
  const origin =
    API_BASE || (typeof window !== "undefined" ? window.location.origin : "");
  const baseTag = origin ? `<base href="${origin}/">` : "";
  const bridgeScript =
    "<script>(function(){var send=function(lvl,args){try{var txt=[].slice.call(args).map(function(a){return typeof a===\"object\"?JSON.stringify(a):String(a);}).join(\" \");window.parent.postMessage({type:\"ray-html-console\",text:(lvl!==\"log\"?\"[\"+lvl+\"] \":\"\")+txt},\"*\");}catch(e){}};[\"log\",\"info\",\"warn\",\"error\"].forEach(function(k){var orig=console[k];console[k]=function(){send(k,arguments);orig&&orig.apply(console,arguments);};});window.addEventListener(\"error\",function(ev){send(\"error\",[ev.message]);});})();</script>";
  const headInject = `${baseTag}${bridgeScript}`;
  if (/<head\b[^>]*>/i.test(rawHtml)) {
    return rawHtml.replace(/<head\b[^>]*>/i, (m) => `${m}${headInject}`);
  }
  if (/<!DOCTYPE\b[^>]*>/i.test(rawHtml)) {
    return rawHtml.replace(/<!DOCTYPE\b[^>]*>/i, (m) => `${m}${headInject}`);
  }
  return `${headInject}${rawHtml}`;
}

export function EditorWorkspace({
  languages,
  initialLanguageId,
  initialProjectTitle,
  activeProject,
  cloudDraft = null,
  isSignedIn = false,
  theme,
  onProjectSaved,
  onCloudWorkspaceSynced,
  onBackHome,
  onOpenProjects,
}: EditorWorkspaceProps) {
  const defaultSpec = useMemo(
    () => languages.find((l) => l.id === initialLanguageId) ?? languages[0],
    [languages, initialLanguageId]
  );

  const isOwner = activeProject?.is_owner !== false;
  const isReadOnly = !isOwner && activeProject?.access_mode === "view";

  const [projectId, setProjectId] = useState<string | null>(activeProject?.id ?? null);
  const [title, setTitle] = useState<string>(
    activeProject?.title ??
      (cloudDraft?.draft_title || initialProjectTitle || `Untitled ${defaultSpec?.name ?? "Code"}`)
  );
  const [languageId, setLanguageId] = useState<string>(
    activeProject?.language ?? cloudDraft?.draft_language ?? defaultSpec?.id ?? "python"
  );
  const [visibility, setVisibility] = useState<ProjectVisibility>(
    activeProject?.visibility ?? "private"
  );
  const [publicAccess, setPublicAccess] = useState<PublicAccessMode>(
    activeProject?.public_access ?? "view"
  );
  const [code, setCode] = useState<string>(
    activeProject?.code ?? (cloudDraft?.draft_code || defaultSpec?.starter_code || "")
  );
  const [result, setResult] = useState<ExecutionResult | null>(() => {
    const out = activeProject?.last_output ?? cloudDraft?.draft_output;
    const st = activeProject?.last_status ?? cloudDraft?.draft_status;
    if (!out) return null;
    return {
      status: (st as ExecutionResult["status"]) || "success",
      stdout: out,
      stderr: "",
      compile_output: "",
      exit_code: st === "success" ? 0 : null,
      duration_ms: 0,
    };
  });
  const [cloudSyncStatus, setCloudSyncStatus] = useState<"idle" | "syncing" | "synced">("idle");

  const [isRunning, setIsRunning] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isInstallingLib, setIsInstallingLib] = useState(false);
  const [dismissedMissingLib, setDismissedMissingLib] = useState(false);
  const [dismissedMissingDataFile, setDismissedMissingDataFile] = useState(false);
  const [uploadingDataFile, setUploadingDataFile] = useState(false);
  const missingDataFileInputRef = useRef<HTMLInputElement | null>(null);
  const [isLibrariesOpen, setIsLibrariesOpen] = useState(false);
  const [packagesState, setPackagesState] = useState<PackagesResponse | null>(null);
  const [saveBanner, setSaveBanner] = useState<string | null>(null);
  const [copiedOutput, setCopiedOutput] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [bugFinderCollapsed, setBugFinderCollapsed] = useState(false);
  const [isScanningBugs, setIsScanningBugs] = useState(false);
  const [isDebuggingAi, setIsDebuggingAi] = useState(false);
  const [bugReport, setBugReport] = useState<BugAnalysisResponse | null>(null);
  const [aiFixSummary, setAiFixSummary] = useState<AiDebugFixResponse | null>(null);
  const [debugMode, setDebugMode] = useState<"deep" | "standard">("deep");
  const [bugFilter, setBugFilter] = useState<string>("all");
  const [debugInstruction, setDebugInstruction] = useState("");
  const [preFixCode, setPreFixCode] = useState<string | null>(null);
  const [showDiffPreview, setShowDiffPreview] = useState(true);
  const [outputTab, setOutputTab] = useState<"all" | "console" | "plots">("all");
  const [mobilePane, setMobilePane] = useState<"code" | "output" | "debug">("code");
  const [htmlConsoleLogs, setHtmlConsoleLogs] = useState<string[]>([]);
  const [inspectedPlot, setInspectedPlot] = useState<{ src: string; index: number } | null>(null);
  const [showOtherLangs, setShowOtherLangs] = useState(false);
  const [aiFixedLines, setAiFixedLines] = useState<number[]>([]);
  const [pendingInputPrompts, setPendingInputPrompts] = useState<DetectedInputPrompt[] | null>(
    null
  );
  const [inputValues, setInputValues] = useState<string[]>([]);
  const [rawInputMode, setRawInputMode] = useState(false);
  const [rawInputText, setRawInputText] = useState("");
  const [pendingDataFilePrompts, setPendingDataFilePrompts] = useState<
    DetectedDataFileRef[] | null
  >(null);
  const [queuedDataFiles, setQueuedDataFiles] = useState<Record<string, DataFile>>({});
  const [executionPhase, setExecutionPhase] = useState<"compiling" | "running" | "installing" | null>(null);
  const [autoInstallLibs, setAutoInstallLibs] = useState(true);
  const [heavyComputeMode, setHeavyComputeMode] = useState(false);
  const [dataFiles, setDataFiles] = useState<DataFile[]>(() => activeProject?.data_files ?? []);
  const [showDataFiles, setShowDataFiles] = useState(false);
  const [showComputeMenu, setShowComputeMenu] = useState(false);
  const [newDataFileName, setNewDataFileName] = useState("");
  const [editingDataFile, setEditingDataFile] = useState<string | null>(null);
  const dataFileInputRef = useRef<HTMLInputElement | null>(null);
  const computeMenuRef = useRef<HTMLDivElement | null>(null);
  const [liveStdout, setLiveStdout] = useState("");
  const [liveStderr, setLiveStderr] = useState("");
  const [terminalInput, setTerminalInput] = useState("");
  const autoRetryStateRef = useRef<{ count: number; seen: Set<string>; loaded: string[] }>({
    count: 0,
    seen: new Set(),
    loaded: [],
  });
  const dockContainerRef = useRef<HTMLDivElement | null>(null);
  const execStreamRef = useRef<ExecutionStreamHandle | null>(null);
  const liveTerminalEndRef = useRef<HTMLDivElement | null>(null);
  const monacoRef = useRef<typeof monaco | null>(null);
  const editorInstanceRef = useRef<monaco.editor.IStandaloneCodeEditor | null>(null);
  const decorationsRef = useRef<monaco.editor.IEditorDecorationsCollection | null>(null);
  const aiFixClearTimerRef = useRef<number | null>(null);
  const loadedSourceKeyRef = useRef<string | null>(null);
  const justSavedIdRef = useRef<string | null>(null);

  const monacoThemeName = getMonacoThemeName(theme);

  useEffect(() => {
    const instance = monacoRef.current ?? monaco;
    defineVibrantThemes(instance);
    instance.editor.setTheme(monacoThemeName);
  }, [monacoThemeName]);

  const currentSpec = useMemo(
    () => languages.find((l) => l.id === languageId) ?? defaultSpec,
    [languages, languageId, defaultSpec]
  );

  useEffect(() => {
    const monacoLang = currentSpec?.monaco_id ?? languageId;
    let active = true;
    void warmUpMonacoLanguage(monacoLang).then(() => {
      if (!active) return;
      const instance = monacoRef.current ?? monaco;
      const model = editorInstanceRef.current?.getModel();
      if (model && monacoLang) {
        instance.editor.setModelLanguage(model, monacoLang);
      }
      defineVibrantThemes(instance);
      instance.editor.setTheme(monacoThemeName);
    });
    return () => {
      active = false;
    };
  }, [currentSpec?.monaco_id, languageId, monacoThemeName]);

  useEffect(() => {
    let cancelled = false;
    void fetchPackages(languageId)
      .then((res) => {
        if (!cancelled) setPackagesState(res);
      })
      .catch(() => {
        if (!cancelled) setPackagesState(null);
      });
    return () => {
      cancelled = true;
    };
  }, [languageId]);

  useEffect(() => {
    void fetchHealth().catch(() => undefined);
    const keepWarmTimer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void fetchHealth().catch(() => undefined);
      }
    }, 210_000);
    return () => window.clearInterval(keepWarmTimer);
  }, []);

  useEffect(() => {
    if (!isLibrariesOpen || packagesState?.language === languageId) return;
    let cancelled = false;
    void fetchPackages(languageId)
      .then((res) => {
        if (!cancelled) setPackagesState(res);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [isLibrariesOpen, packagesState?.language, languageId]);

  useEffect(() => {
    const sourceKey = activeProject
      ? `project:${activeProject.id}`
      : cloudDraft
        ? `draft:${cloudDraft.updated_at}`
        : `new:${defaultSpec?.id ?? "python"}:${initialProjectTitle ?? ""}`;

    if (activeProject && justSavedIdRef.current === activeProject.id) {
      justSavedIdRef.current = null;
      loadedSourceKeyRef.current = sourceKey;
      setVisibility(activeProject.visibility ?? "private");
      setPublicAccess(activeProject.public_access ?? "view");
      return;
    }

    if (loadedSourceKeyRef.current === sourceKey) {
      if (activeProject) {
        setVisibility(activeProject.visibility ?? "private");
        setPublicAccess(activeProject.public_access ?? "view");
      }
      return;
    }
    loadedSourceKeyRef.current = sourceKey;

    if (activeProject) {
      setProjectId(activeProject.id);
      setTitle(activeProject.title);
      setLanguageId(activeProject.language);
      setVisibility(activeProject.visibility ?? "private");
      setPublicAccess(activeProject.public_access ?? "view");
      setCode(activeProject.code);
      setDataFiles(activeProject.data_files ?? []);
      setBugReport(null);
      setAiFixSummary(null);
      setResult(
        activeProject.last_output
          ? {
              status: (activeProject.last_status as ExecutionResult["status"]) || "success",
              stdout: activeProject.last_output,
              stderr: "",
              compile_output: "",
              exit_code: activeProject.last_status === "success" ? 0 : null,
              duration_ms: 0,
            }
          : null
      );
    } else if (cloudDraft) {
      setProjectId(null);
      setTitle(cloudDraft.draft_title || initialProjectTitle || `Untitled ${defaultSpec?.name ?? "Code"}`);
      setLanguageId(cloudDraft.draft_language || defaultSpec?.id || "python");
      setVisibility("private");
      setPublicAccess("view");
      setCode(cloudDraft.draft_code || defaultSpec?.starter_code || "");
      setDataFiles([]);
      setBugReport(null);
      setAiFixSummary(null);
      setResult(
        cloudDraft.draft_output
          ? {
              status: (cloudDraft.draft_status as ExecutionResult["status"]) || "success",
              stdout: cloudDraft.draft_output,
              stderr: "",
              compile_output: "",
              exit_code: cloudDraft.draft_status === "success" ? 0 : null,
              duration_ms: 0,
            }
          : null
      );
    } else {
      setProjectId(null);
      setTitle(initialProjectTitle || `Untitled ${defaultSpec?.name ?? "Code"}`);
      setLanguageId(defaultSpec?.id ?? "python");
      setVisibility("private");
      setPublicAccess("view");
      setCode(defaultSpec?.starter_code ?? "");
      setDataFiles([]);
      setBugReport(null);
      setAiFixSummary(null);
      setResult(null);
    }
  }, [activeProject, cloudDraft, defaultSpec, initialProjectTitle]);

  useEffect(() => {
    if (!showComputeMenu) return;
    const handleOutside = (ev: MouseEvent) => {
      if (computeMenuRef.current && !computeMenuRef.current.contains(ev.target as Node)) {
        setShowComputeMenu(false);
      }
    };
    const handleEsc = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setShowComputeMenu(false);
    };
    window.addEventListener("mousedown", handleOutside);
    window.addEventListener("keydown", handleEsc);
    return () => {
      window.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("keydown", handleEsc);
    };
  }, [showComputeMenu]);

  useEffect(() => {
    return () => {
      execStreamRef.current?.close();
      if (aiFixClearTimerRef.current !== null) {
        window.clearTimeout(aiFixClearTimerRef.current);
      }
    };
  }, []);

  // Sync Monaco highlights for bug lines & AI-repaired lines.
  useEffect(() => {
    const collection = decorationsRef.current;
    if (!collection) return;

    const decorations: monaco.editor.IModelDeltaDecoration[] = [];
    if (aiFixedLines.length > 0) {
      for (const ln of aiFixedLines) {
        decorations.push({
          range: new monaco.Range(ln, 1, ln, 1),
          options: {
            isWholeLine: true,
            className: "monaco-ai-fixed-line",
            linesDecorationsClassName: "monaco-ai-fixed-gutter",
            hoverMessage: { value: "**AI Debugger** repaired this line" },
          },
        });
      }
    } else if (bugReport && !bugReport.clean) {
      for (const bug of bugReport.bugs) {
        if (bug.line && bug.line >= 1) {
          const isWarn = bug.severity === "warning";
          decorations.push({
            range: new monaco.Range(bug.line, 1, bug.line, 1),
            options: {
              isWholeLine: true,
              className: isWarn ? "monaco-ai-bug-warn-line" : "monaco-ai-bug-error-line",
              linesDecorationsClassName: isWarn
                ? "monaco-ai-bug-warn-gutter"
                : "monaco-ai-bug-error-gutter",
              hoverMessage: { value: `**${bug.kind}:** ${bug.message}` },
            },
          });
        }
      }
    }

    collection.set(decorations);
  }, [aiFixedLines, bugReport]);

  // Continuous background cloud auto-save for signed-in accounts.
  useEffect(() => {
    if (!isSignedIn || isReadOnly) return;
    setCloudSyncStatus("syncing");
    const timer = window.setTimeout(() => {
      const combinedOutput = [result?.compile_output, result?.stdout, result?.stderr]
        .filter(Boolean)
        .join("\n");
      const cleanTitle = title.trim() || `Untitled ${currentSpec?.name ?? "Code"}`;
      void saveAccountWorkspace({
        last_view: "editor",
        active_project_id: projectId,
        clear_active_project: !projectId,
        draft_title: cleanTitle,
        draft_language: languageId,
        draft_code: code,
        draft_stdin: "",
        draft_output: combinedOutput,
        draft_status: result?.status ?? "idle",
        theme,
      })
        .then((ws) => {
          onCloudWorkspaceSynced?.(ws);
          setCloudSyncStatus("synced");
        })
        .catch(() => {
          setCloudSyncStatus("idle");
        });

      if (projectId && isOwner) {
        void updateProject(projectId, {
          title: cleanTitle,
          language: languageId,
          code,
          stdin: "",
          data_files: dataFiles,
          last_output: combinedOutput,
          last_status: result?.status ?? "idle",
          visibility,
          public_access: publicAccess,
        })
          .then((saved) => {
            justSavedIdRef.current = saved.id;
            onProjectSaved(saved);
          })
          .catch(() => {
            // Keep silent on background auto-save transient errors.
          });
      }
    }, 1100);

    return () => window.clearTimeout(timer);
  }, [
    isSignedIn,
    isReadOnly,
    isOwner,
    projectId,
    title,
    languageId,
    code,
    dataFiles,
    visibility,
    publicAccess,
    result,
    theme,
    currentSpec,
    onProjectSaved,
    onCloudWorkspaceSynced,
  ]);

  const handleLanguageChange = (nextLangId: string) => {
    if (isReadOnly) return;
    execStreamRef.current?.stop();
    execStreamRef.current = null;
    setIsRunning(false);
    setExecutionPhase(null);
    setAiFixedLines([]);
    const prevSpec = languages.find((l) => l.id === languageId);
    const nextSpec = languages.find((l) => l.id === nextLangId);
    setLanguageId(nextLangId);
    setShowOtherLangs(false);
    setErrorBanner(null);
    setDismissedMissingLib(false);
    setBugReport(null);
    setAiFixSummary(null);

    if (nextSpec) {
      const usingDefaultCode =
        !code.trim() || code.trim() === (prevSpec?.starter_code ?? "").trim();
      if (usingDefaultCode) {
        setCode(nextSpec.starter_code);
      }
      if (!projectId && title.startsWith("Untitled ")) {
        setTitle(`Untitled ${nextSpec.name}`);
      }
    }
  };

  const handleResetTemplate = () => {
    if (currentSpec) {
      setAiFixedLines([]);
      setCode(currentSpec.starter_code);
      setResult(null);
      setBugReport(null);
      setAiFixSummary(null);
    }
  };

  const handleDownload = () => {
    const filename = currentSpec?.filename ?? "main.txt";
    const blob = new Blob([code], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(url);
  };

  const handleCopyOutput = async () => {
    if (!result) return;
    const text = [result.compile_output, result.stdout, result.stderr]
      .filter(Boolean)
      .join("\n");
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopiedOutput(true);
      setTimeout(() => setCopiedOutput(false), 1600);
    } catch {
      // Clipboard API unavailable in restricted contexts.
    }
  };

  const handleFindBugs = useCallback(
    async (explicitOutput?: string, overrideMode?: "deep" | "standard") => {
      if (isScanningBugs) return;
      setIsScanningBugs(true);
      setBugFinderCollapsed(false);
      if (window.innerWidth <= 900) {
        setMobilePane("debug");
      }
      setAiFixSummary(null);
      setBugFilter("all");
      setErrorBanner(null);
      const activeMode = overrideMode ?? debugMode;
      const outputContext =
        explicitOutput ??
        ([result?.compile_output, result?.stderr].filter(Boolean).join("\n") || "");
      try {
        const analysis = await analyzeCodeBugs({
          language: languageId,
          code,
          last_output: outputContext,
          mode: activeMode,
        });
        setBugReport(analysis);
      } catch (err) {
        setErrorBanner(err instanceof Error ? err.message : "Could not scan code for bugs.");
      } finally {
        setIsScanningBugs(false);
      }
    },
    [isScanningBugs, languageId, code, result, debugMode]
  );

  const jumpToEditorLine = useCallback((lineNumber: number | null) => {
    if (!lineNumber || lineNumber < 1) return;
    if (window.innerWidth <= 900) {
      setMobilePane("code");
    }
    const editor = editorInstanceRef.current;
    if (!editor) return;
    editor.revealLineInCenter(lineNumber);
    editor.setPosition({ lineNumber, column: 1 });
    editor.focus();
  }, []);

  const handleDebugWithAi = useCallback(
    async (targetBugIds?: string[]) => {
      if (isDebuggingAi || isReadOnly) return;
      setIsDebuggingAi(true);
      setBugFinderCollapsed(false);
      if (window.innerWidth <= 900) {
        setMobilePane("debug");
      }
      setErrorBanner(null);
      setAiFixedLines([]);
      const snapshotBefore = code;
      const beforeLines = code.split("\n");
      const outputContext = [result?.compile_output, result?.stderr].filter(Boolean).join("\n");
      try {
        const [fixRes] = await Promise.all([
          debugCodeWithAi({
            language: languageId,
            code,
            last_output: outputContext,
            mode: debugMode,
            instruction: debugInstruction.trim(),
            bug_ids: targetBugIds,
          }),
          new Promise((resolve) => window.setTimeout(resolve, 420)),
        ]);

        const nextCode = fixRes.fixed_code || code;
        const afterLines = nextCode.split("\n");
        const changedLineNumbers =
          fixRes.changed_lines && fixRes.changed_lines.length > 0
            ? fixRes.changed_lines
            : afterLines
                .map((ln, idx) => (ln !== beforeLines[idx] ? idx + 1 : -1))
                .filter((idx) => idx > 0);

        if (fixRes.fixed_code && fixRes.fixed_code !== code) {
          setPreFixCode(snapshotBefore);
          setCode(fixRes.fixed_code);
          setShowDiffPreview(true);
        }
        setAiFixSummary(fixRes);
        setBugReport({
          language: languageId,
          mode: debugMode,
          bug_count: fixRes.remaining_count,
          clean: fixRes.clean,
          score: fixRes.score_after ?? (fixRes.clean ? 100 : undefined),
          summary: fixRes.clean
            ? "AI repaired all detected bugs — code is clean and verified."
            : `Remaining issue(s): ${fixRes.remaining_count}`,
          bugs: fixRes.remaining_bugs,
        });

        if (changedLineNumbers.length > 0) {
          setAiFixedLines(changedLineNumbers);
          editorInstanceRef.current?.revealLineInCenterIfOutsideViewport(changedLineNumbers[0]);
          if (aiFixClearTimerRef.current !== null) {
            window.clearTimeout(aiFixClearTimerRef.current);
          }
          aiFixClearTimerRef.current = window.setTimeout(() => {
            setAiFixedLines([]);
          }, 4200);
        }
      } catch (err) {
        setErrorBanner(
          err instanceof Error ? err.message : "AI Debugger could not repair the code."
        );
      } finally {
        setIsDebuggingAi(false);
      }
    },
    [isDebuggingAi, isReadOnly, languageId, code, result, debugMode, debugInstruction]
  );

  const handleUndoAiFix = useCallback(() => {
    if (preFixCode === null || isReadOnly) return;
    setCode(preFixCode);
    setPreFixCode(null);
    setAiFixSummary(null);
    setAiFixedLines([]);
  }, [preFixCode, isReadOnly]);

  const handleStopRun = useCallback(() => {
    execStreamRef.current?.stop();
  }, []);

  const finalizeExecutionResult = useCallback(
    async (
      execResult: ExecutionResult,
      targetCode: string,
      stdinUsed: string,
      timeoutUsed?: number,
      dataFilesOverride?: DataFile[]
    ) => {
      execStreamRef.current = null;
      const activeDataFiles = dataFilesOverride ?? dataFiles;
      const missingPkg = execResult.missing_package;
      if (
        autoInstallLibs &&
        missingPkg &&
        !autoRetryStateRef.current.seen.has(missingPkg) &&
        autoRetryStateRef.current.count < 2
      ) {
        autoRetryStateRef.current.seen.add(missingPkg);
        autoRetryStateRef.current.count += 1;
        setExecutionPhase("installing");
        setIsInstallingLib(true);
        try {
          const nextPackages = await installPackage(languageId, missingPkg);
          setPackagesState(nextPackages);
          autoRetryStateRef.current.loaded.push(missingPkg);
          const rerun = await executeCode({
            language: languageId,
            code: targetCode,
            stdin: stdinUsed,
            theme,
            timeout_seconds: timeoutUsed,
            auto_install: true,
            data_files: activeDataFiles,
          });
          const mergedLoaded = Array.from(
            new Set([
              ...autoRetryStateRef.current.loaded,
              ...(rerun.auto_installed_packages ?? []),
            ])
          );
          rerun.auto_installed_packages = mergedLoaded;
          await finalizeExecutionResult(
            rerun,
            targetCode,
            stdinUsed,
            timeoutUsed,
            activeDataFiles
          );
          return;
        } catch {
          // Fall through to normal error display with manual install prompt
        } finally {
          setIsInstallingLib(false);
        }
      }

      if (
        autoRetryStateRef.current.loaded.length > 0 &&
        (!execResult.auto_installed_packages || execResult.auto_installed_packages.length === 0)
      ) {
        execResult = {
          ...execResult,
          auto_installed_packages: [...autoRetryStateRef.current.loaded],
        };
      }

      setIsRunning(false);
      setExecutionPhase(null);
      setResult(execResult);
      setOutputTab("all");
      if (
        (execResult.status === "compile_error" || execResult.status === "runtime_error") &&
        !execResult.missing_package
      ) {
        const errOut = [execResult.compile_output, execResult.stderr]
          .filter(Boolean)
          .join("\n");
        void analyzeCodeBugs({
          language: languageId,
          code: targetCode,
          last_output: errOut,
        })
          .then((analysis) => {
            setBugReport(analysis);
            if (!analysis.clean) {
              setBugFinderCollapsed(false);
            }
          })
          .catch(() => undefined);
      } else if (execResult.status === "success") {
        setBugReport(null);
      }
    },
    [languageId, autoInstallLibs, theme, dataFiles]
  );

  const runWithStdin = useCallback(
    async (
      stdinPayload: string,
      codeOverride?: string,
      timeoutOverride?: number,
      dataFilesOverride?: DataFile[]
    ) => {
      if (isRunning) return;
      const targetCode = codeOverride ?? code;
      const requestedTimeout = timeoutOverride ?? (heavyComputeMode ? 180 : undefined);
      const activeDataFiles = dataFilesOverride ?? dataFiles;
      autoRetryStateRef.current = { count: 0, seen: new Set(), loaded: [] };
      execStreamRef.current?.close();
      if (window.innerWidth <= 900) {
        setMobilePane("output");
      }
      setIsRunning(true);
      setExecutionPhase(
        ["cpp", "c", "java", "go", "rust"].includes(languageId) ? "compiling" : "running"
      );
      setResult(null);
      setHtmlConsoleLogs([]);
      setLiveStdout("");
      setLiveStderr("");
      setTerminalInput("");
      setErrorBanner(null);
      setDismissedMissingLib(false);
      setDismissedMissingDataFile(false);
      setAiFixSummary(null);

      if (languageId === "html") {
        setExecutionPhase(null);
        setIsRunning(false);
        setBugReport(null);
        setResult({
          status: "success",
          stdout: "HTML5 document rendered cleanly in live preview.",
          stderr: "",
          compile_output: "",
          exit_code: 0,
          duration_ms: 1,
          html_preview: targetCode,
        });
        setOutputTab("all");
        return;
      }

      const needsInteractivePty =
        !stdinPayload && extractInteractiveInputPrompts(languageId, targetCode).length > 0;

      if (!needsInteractivePty) {
        try {
          const execResult = await executeCode({
            language: languageId,
            code: targetCode,
            stdin: stdinPayload,
            theme,
            timeout_seconds: requestedTimeout,
            auto_install: autoInstallLibs,
            data_files: activeDataFiles,
          });
          await finalizeExecutionResult(
            execResult,
            targetCode,
            stdinPayload,
            requestedTimeout,
            activeDataFiles
          );
        } catch (err) {
          setErrorBanner(err instanceof Error ? err.message : "Failed to run code.");
          setIsRunning(false);
          setExecutionPhase(null);
        }
        return;
      }

      try {
        const handle = openExecutionStream(
          {
            language: languageId,
            code: targetCode,
            stdin: stdinPayload,
            theme,
            timeout_seconds: requestedTimeout,
            auto_install: autoInstallLibs,
            data_files: activeDataFiles,
          },
          {
            onStatus(phase) {
              setExecutionPhase(phase);
            },
            onChunk(stream, text) {
              if (stream === "stderr") {
                setLiveStderr((prev) => prev + text);
              } else {
                setLiveStdout((prev) => prev + text);
              }
            },
            onDone(execResult) {
              void finalizeExecutionResult(
                execResult,
                targetCode,
                stdinPayload,
                requestedTimeout,
                activeDataFiles
              );
            },
            onFallbackNeeded() {
              execStreamRef.current = null;
              void executeCode({
                language: languageId,
                code: targetCode,
                stdin: stdinPayload,
                theme,
                timeout_seconds: requestedTimeout,
                auto_install: autoInstallLibs,
                data_files: activeDataFiles,
              })
                .then((execResult) => {
                  void finalizeExecutionResult(
                    execResult,
                    targetCode,
                    stdinPayload,
                    requestedTimeout,
                    activeDataFiles
                  );
                })
                .catch((err) => {
                  setErrorBanner(err instanceof Error ? err.message : "Failed to run code.");
                  setIsRunning(false);
                  setExecutionPhase(null);
                });
            },
          }
        );
        execStreamRef.current = handle;
      } catch (err) {
        setErrorBanner(err instanceof Error ? err.message : "Failed to run code.");
        setIsRunning(false);
        setExecutionPhase(null);
      }
    },
    [isRunning, code, heavyComputeMode, autoInstallLibs, dataFiles, languageId, theme, finalizeExecutionResult]
  );

  const handleSendLiveStdin = (e: React.FormEvent) => {
    e.preventDefault();
    if (!isRunning || !execStreamRef.current) return;
    const payload = `${terminalInput}\n`;
    setLiveStdout((prev) => `${prev}${terminalInput}\n`);
    setTerminalInput("");
    execStreamRef.current.sendStdin(payload);
  };

  useEffect(() => {
    const onHtmlMessage = (event: MessageEvent) => {
      const payload = event.data as { type?: string; text?: string } | null;
      if (payload && payload.type === "ray-html-console" && typeof payload.text === "string") {
        setHtmlConsoleLogs((prev) => [...prev.slice(-80), payload.text!]);
      }
    };
    window.addEventListener("message", onHtmlMessage);
    return () => window.removeEventListener("message", onHtmlMessage);
  }, []);

  useEffect(() => {
    if (isRunning) {
      liveTerminalEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [isRunning, liveStdout, liveStderr]);

  const reportEmptyCodeDetection = useCallback(() => {
    setResult({
      status: "runtime_error",
      stdout: "",
      stderr: "No code detected in the editor. Write some code before running.",
      compile_output: "",
      exit_code: 1,
      duration_ms: 0,
    });
    setOutputTab("all");
    setAiFixSummary(null);
    setBugReport({
      language: languageId,
      mode: debugMode,
      bug_count: 1,
      clean: false,
      score: 0,
      summary: "No code detected in the editor. Write some code first to run or debug.",
      bugs: [
        {
          id: "empty-code-1",
          severity: "warning",
          category: "syntax",
          kind: "Empty Editor / No Code",
          line: 1,
          message: "No source code found in the editor.",
          suggestion: `Write some ${currentSpec?.name ?? languageId} code before running Output or Debugger.`,
          auto_fixable: false,
        },
      ],
    });
    setBugFinderCollapsed(false);
    if (window.innerWidth <= 900) {
      setMobilePane("output");
    }
  }, [languageId, debugMode, currentSpec?.name]);

  const handleRun = useCallback(async () => {
    if (isRunning) return;
    if (!code.trim()) {
      reportEmptyCodeDetection();
      return;
    }
    const missingDataRefs = extractMissingDataFiles(languageId, code, dataFiles);
    if (missingDataRefs.length > 0) {
      setQueuedDataFiles({});
      setPendingDataFilePrompts(missingDataRefs);
      return;
    }
    await runWithStdin("", code);
  }, [isRunning, languageId, code, dataFiles, runWithStdin, reportEmptyCodeDetection]);

  const handleOpenBatchInputModal = useCallback(() => {
    if (isRunning) return;
    if (!code.trim()) {
      reportEmptyCodeDetection();
      return;
    }
    const prompts = extractInteractiveInputPrompts(languageId, code);
    const resolved =
      prompts.length > 0
        ? prompts
        : [{ id: "manual-stdin-0", label: "Standard Input (stdin)" }];
    setInputValues((prev) => resolved.map((_, idx) => prev[idx] ?? ""));
    setRawInputMode(prompts.length === 0);
    setPendingInputPrompts(resolved);
  }, [isRunning, languageId, code, reportEmptyCodeDetection]);

  const handleLoadMissingLibrary = async (pkgName: string) => {
    if (isInstallingLib) return;
    setIsInstallingLib(true);
    setErrorBanner(null);
    try {
      const nextPackages = await installPackage(languageId, pkgName);
      setPackagesState(nextPackages);
      setIsRunning(true);
      const rerun = await executeCode({
        language: languageId,
        code,
        stdin: "",
        theme,
        timeout_seconds: heavyComputeMode ? 180 : undefined,
        auto_install: autoInstallLibs,
        data_files: dataFiles,
      });
      setResult(rerun);
      setOutputTab("all");
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : `Could not download '${pkgName}'.`
      );
    } finally {
      setIsInstallingLib(false);
      setIsRunning(false);
    }
  };

  const handleUploadMissingDataFile = async (missingRef: string, file: File) => {
    if (uploadingDataFile || isRunning) return;
    setUploadingDataFile(true);
    setErrorBanner(null);
    try {
      const targetName = resolveTargetDataFileName(missingRef);
      const uploaded = await readBrowserDataFile(file, targetName);
      const nextFiles = mergeDataFiles(dataFiles, [
        { name: uploaded.name, content: uploaded.content },
      ]);
      setDataFiles(nextFiles);
      setDismissedMissingDataFile(false);
      await runWithStdin(rawInputText, code, undefined, nextFiles);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : `Could not upload dataset '${file.name}'.`
      );
    } finally {
      setUploadingDataFile(false);
    }
  };

  const handleEditorMount = (
    editorInstance: monaco.editor.IStandaloneCodeEditor,
    monacoInstance: typeof monaco
  ) => {
    editorInstanceRef.current = editorInstance;
    monacoRef.current = monacoInstance;
    decorationsRef.current = editorInstance.createDecorationsCollection();
    defineVibrantThemes(monacoInstance);
    monacoInstance.editor.setTheme(monacoThemeName);
    const model = editorInstance.getModel();
    if (model && currentSpec?.monaco_id) {
      monacoInstance.editor.setModelLanguage(model, currentSpec.monaco_id);
    }
    void warmUpMonacoLanguage(currentSpec?.monaco_id ?? languageId).then(() => {
      defineVibrantThemes(monacoInstance);
      monacoInstance.editor.setTheme(monacoThemeName);
    });
  };

  const handleSave = useCallback(async () => {
    if (isSaving || isReadOnly) return;
    setIsSaving(true);
    setErrorBanner(null);
    const cleanTitle = title.trim() || `Untitled ${currentSpec?.name ?? "Project"}`;
    const combinedOutput = [result?.compile_output, result?.stdout, result?.stderr]
      .filter(Boolean)
      .join("\n");

    try {
      const saved = projectId
        ? await updateProject(projectId, {
            title: cleanTitle,
            language: languageId,
            code,
            stdin: "",
            data_files: dataFiles,
            last_output: combinedOutput,
            last_status: result?.status ?? "idle",
            ...(isOwner ? { visibility, public_access: publicAccess } : {}),
          })
        : await createProject({
            title: cleanTitle,
            language: languageId,
            code,
            stdin: "",
            data_files: dataFiles,
            last_output: combinedOutput,
            last_status: result?.status ?? "idle",
            visibility,
            public_access: publicAccess,
          });

      justSavedIdRef.current = saved.id;
      setProjectId(saved.id);
      setTitle(saved.title);
      onProjectSaved(saved);
      setSaveBanner("Saved");
      setTimeout(() => setSaveBanner(null), 2000);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Could not save project.");
    } finally {
      setIsSaving(false);
    }
  }, [
    isSaving,
    isReadOnly,
    isOwner,
    title,
    currentSpec,
    result,
    projectId,
    languageId,
    code,
    dataFiles,
    visibility,
    publicAccess,
    onProjectSaved,
  ]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && pendingDataFilePrompts) {
        event.preventDefault();
        setPendingDataFilePrompts(null);
      } else if (event.key === "Escape" && pendingInputPrompts) {
        event.preventDefault();
        setPendingInputPrompts(null);
      } else if (event.key === "Escape" && inspectedPlot) {
        event.preventDefault();
        setInspectedPlot(null);
      } else if (event.key === "Escape" && showOtherLangs) {
        event.preventDefault();
        setShowOtherLangs(false);
      } else if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
        event.preventDefault();
        void handleRun();
      } else if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        void handleSave();
      }
    };
    const onPointerDownOutside = (event: MouseEvent) => {
      if (
        showOtherLangs &&
        dockContainerRef.current &&
        !dockContainerRef.current.contains(event.target as Node)
      ) {
        setShowOtherLangs(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("mousedown", onPointerDownOutside);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("mousedown", onPointerDownOutside);
    };
  }, [handleRun, handleSave, pendingDataFilePrompts, pendingInputPrompts, inspectedPlot, showOtherLangs]);

  const statusBadge = () => {
    if (!result) return <span className="badge badge-neutral">Ready</span>;
    if (result.status === "success") {
      return (
        <span className="badge badge-success">
          Exit 0 {result.duration_ms ? `• ${result.duration_ms}ms` : ""}
        </span>
      );
    }
    if (result.status === "compile_error" || result.status === "timeout") {
      return (
        <span className="badge badge-warn">
          {result.status === "compile_error" ? "Compile Error" : "Timed Out"}
          {result.duration_ms ? ` • ${result.duration_ms}ms` : ""}
        </span>
      );
    }
    return (
      <span className="badge badge-error">
        {result.exit_code !== null ? `Exit ${result.exit_code}` : "Error"}
        {result.duration_ms ? ` • ${result.duration_ms}ms` : ""}
      </span>
    );
  };

  return (
    <div className="workspace-root">
      <div className="editor-toolbar">
        <div className="toolbar-section toolbar-left-section">
          <div className="toolbar-segmented" role="group" aria-label="Workspace navigation">
            <button
              type="button"
              className="btn-segment"
              onClick={onBackHome}
              title="Back to Home"
            >
              <Home size={14} />
              <span>Home</span>
            </button>
            <button
              type="button"
              className="btn-segment"
              onClick={onOpenProjects}
              title="Browse saved projects"
            >
              <FolderOpen size={14} />
              <span>Projects</span>
            </button>
          </div>

          <div className="toolbar-divider" aria-hidden="true" />

          <div className="toolbar-project-group" role="group" aria-label="Project settings">
            {currentSpec && (
              <div
                className="active-lang-pill"
                style={{
                  background: getTechStyle(currentSpec.id).bg,
                  borderColor: getTechStyle(currentSpec.id).border,
                  color: getTechStyle(currentSpec.id).accent,
                }}
                title={currentSpec.version_hint}
              >
                <LanguageLogo languageId={currentSpec.id} size={17} />
                <span>{currentSpec.name}</span>
              </div>
            )}

            <input
              type="text"
              className="title-input"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Project title..."
              aria-label="Project title"
              readOnly={isReadOnly}
            />

            {isOwner && (
              <select
                className="lang-select"
                value={visibility === "private" ? "private" : `public-${publicAccess}`}
                onChange={(e) => {
                  const v = e.target.value;
                  if (v === "private") {
                    setVisibility("private");
                  } else if (v === "public-view") {
                    setVisibility("public");
                    setPublicAccess("view");
                  } else {
                    setVisibility("public");
                    setPublicAccess("edit");
                  }
                }}
                aria-label="Project visibility"
                title="Project visibility"
              >
                <option value="private">Private (Only You)</option>
                <option value="public-view">Public — Only View</option>
                <option value="public-edit">Public — View &amp; Edit</option>
              </select>
            )}

            {isSignedIn && !isReadOnly && (
              <span
                className="cloud-sync-pill"
                title="All code, projects, friends, and chats sync to your account across devices"
              >
                <Cloud size={13} />
                {cloudSyncStatus === "syncing" ? "Syncing..." : "Cloud Saved"}
              </span>
            )}
          </div>
        </div>

        <div className="toolbar-section toolbar-right-section">
          <div className="toolbar-segmented toolbar-tools-group" role="group" aria-label="Libraries, data files, and runtime options">
            <button
              type="button"
              className="btn-segment"
              onClick={() => setIsLibrariesOpen(true)}
              title="Browse & download libraries and NLP corpora"
            >
              <Package size={14} />
              <span>Libraries</span>
              {packagesState && (
                <span className="libs-count-pill">
                  {packagesState.packages.filter((p) => p.installed).length}
                </span>
              )}
            </button>

            <button
              type="button"
              className={`btn-segment ${showDataFiles || dataFiles.length > 0 ? "is-highlighted" : ""}`}
              onClick={() => setShowDataFiles((prev) => !prev)}
              aria-expanded={showDataFiles}
              title="Attach or create CSV, JSON, TXT, lexicon, or image files"
            >
              <FileText size={14} />
              <span>Data Files</span>
              <span className="libs-count-pill">{dataFiles.length}</span>
            </button>

            <div className="compute-menu-anchor" ref={computeMenuRef}>
              <button
                type="button"
                className={`btn-segment ${heavyComputeMode || showComputeMenu ? "is-amber" : ""}`}
                onClick={() => setShowComputeMenu((prev) => !prev)}
                aria-expanded={showComputeMenu}
                aria-haspopup="menu"
                title="Configure Auto-Libs and execution timeout budget"
              >
                <SlidersHorizontal size={14} />
                <span>{heavyComputeMode ? "180s" : "Options"}</span>
                <ChevronDown size={13} />
              </button>

              {showComputeMenu && (
                <div className="compute-options-popover" role="menu" aria-label="Execution options">
                  <div className="compute-popover-title">Execution Options</div>

                  <button
                    type="button"
                    role="menuitemcheckbox"
                    aria-checked={autoInstallLibs}
                    className="compute-option-row"
                    onClick={() => setAutoInstallLibs((prev) => !prev)}
                  >
                    <div className="compute-option-text">
                      <strong>Auto-Load Missing Libs</strong>
                      <span>Install missing packages &amp; data corpora on Run</span>
                    </div>
                    <span className={`compute-pill ${autoInstallLibs ? "on-emerald" : "off"}`}>
                      {autoInstallLibs ? "ON" : "OFF"}
                    </span>
                  </button>

                  <button
                    type="button"
                    role="menuitemcheckbox"
                    aria-checked={heavyComputeMode}
                    className="compute-option-row"
                    onClick={() => setHeavyComputeMode((prev) => !prev)}
                  >
                    <div className="compute-option-text">
                      <strong>Heavy Compute Mode</strong>
                      <span>Extend run &amp; compile timeout to 180s</span>
                    </div>
                    <span className={`compute-pill ${heavyComputeMode ? "on-amber" : "off"}`}>
                      {heavyComputeMode ? "180s" : "120s"}
                    </span>
                  </button>
                </div>
              )}
            </div>
          </div>

          <div className="toolbar-actions-group">
            {!isReadOnly && (
              <button
                type="button"
                className="btn btn-save"
                onClick={() => void handleSave()}
                disabled={isSaving}
              >
                {saveBanner ? <Check size={15} /> : <Save size={15} />}
                {isSaving ? "Saving..." : saveBanner ?? (projectId ? "Update" : "Save Project")}
              </button>
            )}

            {isRunning ? (
              <button
                type="button"
                className="btn btn-stop-run"
                onClick={handleStopRun}
                title="Stop running process"
              >
                <Square size={14} />
                Stop
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void handleRun()}
                title="Run code (Ctrl/Cmd + Enter)"
              >
                <Play size={15} />
                Run Code
              </button>
            )}
          </div>
        </div>
      </div>

      {isReadOnly && (
        <div className="readonly-banner">
          <Eye size={15} />
          <span>
            <strong>Only View Mode</strong>
            {activeProject?.owner_username ? ` (shared by @${activeProject.owner_username})` : ""}
            {" — "}You can inspect and run this code, but editing and saving are disabled.
          </span>
        </div>
      )}

      {errorBanner && (
        <div
          style={{
            padding: "8px 20px",
            background: "rgba(244, 63, 94, 0.14)",
            borderBottom: "1px solid rgba(244, 63, 94, 0.3)",
            color: "var(--accent-rose)",
            fontSize: "0.86rem",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "12px",
          }}
        >
          <span>{errorBanner}</span>
          <button
            type="button"
            className="console-action-btn"
            onClick={() => setErrorBanner(null)}
            aria-label="Dismiss error"
            style={{ color: "var(--accent-rose)" }}
          >
            Dismiss
          </button>
        </div>
      )}

      <div className="workspace-main">
        <div className="language-dock-shell" ref={dockContainerRef}>
          <aside className="language-dock" aria-label="Selected language and Others">
            <div className="dock-header">LANG</div>
            <div className="dock-items">
              {currentSpec && (
                <button
                  type="button"
                  className="dock-item active"
                  style={{
                    borderColor: getTechStyle(currentSpec.id).border,
                    background: getTechStyle(currentSpec.id).bg,
                    boxShadow: `0 0 18px ${getTechStyle(currentSpec.id).bg}`,
                  }}
                  onClick={() => setShowOtherLangs(false)}
                  title={`${currentSpec.name} (${currentSpec.version_hint})`}
                  aria-label={`Selected language: ${currentSpec.name}`}
                  aria-pressed="true"
                >
                  <span
                    className="dock-active-bar"
                    style={{ background: getTechStyle(currentSpec.id).accent }}
                  />
                  <span className="dock-logo-wrap">
                    <LanguageLogo languageId={currentSpec.id} size={26} />
                  </span>
                  <span
                    className="dock-label"
                    style={{ color: getTechStyle(currentSpec.id).accent }}
                  >
                    {currentSpec.name}
                  </span>
                </button>
              )}

              {!isReadOnly && languages.length > 1 && (
                <button
                  type="button"
                  className={`dock-item dock-others-btn ${showOtherLangs ? "active" : ""}`}
                  onClick={() => setShowOtherLangs((prev) => !prev)}
                  title="Switch to another programming language"
                  aria-label="Others"
                  aria-expanded={showOtherLangs}
                >
                  <span className="dock-logo-wrap">
                    <Layers size={22} color="var(--accent-cyan)" />
                  </span>
                  <span className="dock-label">Others</span>
                </button>
              )}
            </div>
          </aside>

          {showOtherLangs && !isReadOnly && (
            <div className="other-langs-popover" role="menu" aria-label="Other programming languages">
              <div className="other-langs-head">
                <span>Choose Language</span>
                <button
                  type="button"
                  className="console-action-btn"
                  onClick={() => setShowOtherLangs(false)}
                  aria-label="Close languages menu"
                >
                  <X size={13} />
                </button>
              </div>
              <div className="other-langs-grid">
                {languages
                  .filter((lang) => lang.id !== currentSpec?.id)
                  .map((lang) => {
                    const style = getTechStyle(lang.id);
                    return (
                      <button
                        key={lang.id}
                        type="button"
                        role="menuitem"
                        className="other-lang-option"
                        onClick={() => handleLanguageChange(lang.id)}
                        title={`${lang.name} (${lang.version_hint})`}
                      >
                        <span
                          className="other-lang-logo-box"
                          style={{
                            background: style.bg,
                            borderColor: style.border,
                          }}
                        >
                          <LanguageLogo languageId={lang.id} size={22} />
                        </span>
                        <span className="other-lang-meta">
                          <strong>{lang.name}</strong>
                          <small>{lang.version_hint}</small>
                        </span>
                      </button>
                    );
                  })}
              </div>
            </div>
          )}
        </div>

        <div className="mobile-pane-switcher" role="tablist" aria-label="Editor sections">
          <button
            type="button"
            role="tab"
            aria-selected={mobilePane === "code"}
            className={`mobile-pane-tab ${mobilePane === "code" ? "active" : ""}`}
            onClick={() => setMobilePane("code")}
          >
            <TerminalSquare size={14} />
            <span>Code</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mobilePane === "output"}
            className={`mobile-pane-tab ${mobilePane === "output" ? "active" : ""}`}
            onClick={() => setMobilePane("output")}
          >
            <Play size={14} />
            <span>Output</span>
            {(result || isRunning || liveStdout || liveStderr) && (
              <span
                className={`mobile-pane-dot ${
                  result?.status === "runtime_error" || result?.status === "compile_error"
                    ? "err"
                    : "ok"
                }`}
              />
            )}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mobilePane === "debug"}
            className={`mobile-pane-tab ${mobilePane === "debug" ? "active" : ""}`}
            onClick={() => setMobilePane("debug")}
          >
            <Bug size={14} />
            <span>Debugger</span>
            {bugReport && (
              <span className={`mobile-pane-count ${bugReport.clean ? "ok" : "warn"}`}>
                {bugReport.clean ? "OK" : bugReport.bug_count}
              </span>
            )}
          </button>
        </div>

        <div className={`workspace-panes mobile-pane-${mobilePane}`}>
        <section className="editor-pane" aria-label="Code editor">
          <div className="pane-header editor-pane-header">
            <span className="editor-file-meta">
              <span className="editor-filename">{currentSpec?.filename ?? "main"}</span>
              {currentSpec && (
                <span
                  className="mini-tag"
                  style={{
                    color: getTechStyle(currentSpec.id).accent,
                    borderColor: getTechStyle(currentSpec.id).border,
                    background: getTechStyle(currentSpec.id).bg,
                    textTransform: "none",
                  }}
                >
                  {currentSpec.name}
                </span>
              )}
              <span className="editor-lines-pill">
                {code ? code.split(/\r?\n/).length : 0} lines
              </span>
            </span>

            <div className="editor-pane-actions">
              {!isReadOnly && (
                <>
                  <button
                    type="button"
                    className="console-action-btn"
                    onClick={() => {
                      setAiFixedLines([]);
                      setPreFixCode(null);
                      setErrorBanner(null);
                      setCode("");
                      setResult(null);
                      setBugReport(null);
                      setAiFixSummary(null);
                    }}
                    disabled={!code}
                    title="Clear code in editor"
                  >
                    <Eraser size={13} />
                    Clear
                  </button>
                  <button
                    type="button"
                    className="console-action-btn"
                    onClick={handleResetTemplate}
                    title="Reset code to language starter template"
                  >
                    <RotateCcw size={13} />
                    Reset
                  </button>
                </>
              )}
              <button
                type="button"
                className="console-action-btn"
                onClick={handleDownload}
                title="Download source file"
              >
                <Download size={13} />
                Download
              </button>
              <span className="shortcut-kbd-hint">Ctrl/Cmd + Enter</span>
            </div>
          </div>

          {showDataFiles && (
            <div className="data-files-drawer">
              <div className="data-files-drawer-head">
                <span className="data-files-hint">
                  Workspace Data &amp; Images (read by filename, e.g. <code>data.csv</code> or <code>photo.png</code>)
                </span>
                <input
                  ref={dataFileInputRef}
                  type="file"
                  multiple
                  style={{ display: "none" }}
                  onChange={(e) => {
                    const files = Array.from(e.target.files ?? []);
                    files.forEach((f) => {
                      void readBrowserDataFile(f)
                        .then((loaded) => {
                          setDataFiles((prev) =>
                            mergeDataFiles(prev, [{ name: loaded.name, content: loaded.content }])
                          );
                          if (loaded.isText || loaded.isImage) setEditingDataFile(loaded.name);
                        })
                        .catch((err) => {
                          setErrorBanner(
                            err instanceof Error ? err.message : `Could not read '${f.name}'.`
                          );
                        });
                    });
                    e.target.value = "";
                  }}
                />
                {!isReadOnly && (
                  <div className="data-files-controls">
                    <button
                      type="button"
                      className="console-action-btn"
                      onClick={() => dataFileInputRef.current?.click()}
                    >
                      <Upload size={12} />
                      Upload File / Image
                    </button>
                    <form
                      className="data-files-new-form"
                      onSubmit={(e) => {
                        e.preventDefault();
                        const clean = newDataFileName.trim().replace(/^\/+/, "");
                        if (!clean) return;
                        setDataFiles((prev) =>
                          prev.some((f) => f.name.toLowerCase() === clean.toLowerCase())
                            ? prev
                            : [...prev, { name: clean, content: "" }].slice(0, 25)
                        );
                        setEditingDataFile(clean);
                        setNewDataFileName("");
                      }}
                    >
                      <input
                        type="text"
                        className="lib-custom-input data-files-name-input"
                        value={newDataFileName}
                        onChange={(e) => setNewDataFileName(e.target.value)}
                        placeholder="data.csv / input.txt"
                      />
                      <button type="submit" className="console-action-btn" disabled={!newDataFileName.trim()}>
                        <Plus size={12} />
                        New
                      </button>
                    </form>
                  </div>
                )}
              </div>

              {dataFiles.length > 0 && (
                <div className="data-files-chips">
                  {dataFiles.map((df) => {
                    const imgPreview = getDataFileImagePreviewSrc(df);
                    const isImg = Boolean(imgPreview) || isImageFileName(df.name);
                    return (
                      <span
                        key={df.name}
                        className={`data-file-chip ${editingDataFile === df.name ? "active" : ""}`}
                        onClick={() =>
                          setEditingDataFile((cur) => (cur === df.name ? null : df.name))
                        }
                      >
                        {isImg ? (
                          <ImageIcon size={11} color="var(--accent-cyan)" />
                        ) : (
                          <FileText size={11} />
                        )}
                        <span>{df.name}</span>
                        {!isReadOnly && (
                          <button
                            type="button"
                            aria-label={`Remove ${df.name}`}
                            className="data-file-remove-btn"
                            onClick={(ev) => {
                              ev.stopPropagation();
                              setDataFiles((prev) => prev.filter((item) => item.name !== df.name));
                              if (editingDataFile === df.name) setEditingDataFile(null);
                            }}
                          >
                            <X size={11} />
                          </button>
                        )}
                      </span>
                    );
                  })}
                </div>
              )}

              {editingDataFile && (() => {
                const targetFile = dataFiles.find((f) => f.name === editingDataFile);
                if (!targetFile) return null;
                const imagePreview = getDataFileImagePreviewSrc(targetFile);
                if (imagePreview) {
                  const approxKb = Math.max(1, Math.round((targetFile.content.length * 0.75) / 1024));
                  return (
                    <div className="data-file-image-preview">
                      <img
                        src={imagePreview}
                        alt={targetFile.name}
                        className="data-file-image-thumb"
                      />
                      <div className="data-files-hint">
                        <div>
                          Image <code>{targetFile.name}</code> attached (~{approxKb} KB)
                        </div>
                        <div style={{ fontSize: "0.72rem", opacity: 0.78, fontWeight: 500 }}>
                          Ready for PIL (<code>Image.open</code>), OpenCV (<code>cv2.imread</code>), matplotlib, HTML, or Node/Java/C++.
                        </div>
                      </div>
                    </div>
                  );
                }
                if (targetFile.content.startsWith("data:")) {
                  return (
                    <div className="data-files-hint">
                      Binary file <code>{targetFile.name}</code> attached ({Math.round(targetFile.content.length * 0.75)} bytes).
                    </div>
                  );
                }
                return (
                  <textarea
                    className="data-files-editor"
                    value={targetFile.content}
                    readOnly={isReadOnly}
                    onChange={(e) => {
                      const val = e.target.value;
                      setDataFiles((prev) =>
                        prev.map((item) =>
                          item.name === targetFile.name ? { ...item, content: val } : item
                        )
                      );
                    }}
                    placeholder={`Contents of ${targetFile.name}...`}
                    rows={4}
                  />
                );
              })()}
            </div>
          )}

          <div
            className={`editor-surface ${
              isDebuggingAi || isScanningBugs ? "ai-debugging-active" : ""
            }`.trim()}
          >
            {(isDebuggingAi || isScanningBugs) && (
              <div className="ai-debug-scan-overlay" aria-hidden="true">
                <div className="ai-debug-scan-beam" />
                <span className="ai-debug-live-badge">
                  <Sparkles size={13} className="spin" />
                  {isDebuggingAi ? "AI Debugging & Highlighting..." : "Scanning for Bugs..."}
                </span>
              </div>
            )}

            {currentSpec && (
              <div className="editor-watermark" aria-hidden="true">
                <LanguageLogo languageId={currentSpec.id} size={150} />
              </div>
            )}
            <Editor
              height="100%"
              language={currentSpec?.monaco_id ?? "python"}
              value={code}
              onChange={(val) => setCode(val ?? "")}
              beforeMount={defineVibrantThemes}
              onMount={handleEditorMount}
              theme={monacoThemeName}
              options={{
                fontSize: 14,
                fontFamily:
                  '"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace',
                readOnly: isReadOnly,
                minimap: { enabled: false },
                stickyScroll: { enabled: false },
                padding: { top: 14, bottom: 14 },
                scrollBeyondLastLine: false,
                automaticLayout: true,
                tabSize: 4,
                wordWrap: "on",
                bracketPairColorization: { enabled: true },
                "semanticHighlighting.enabled": true,
              }}
            />
          </div>
        </section>

        <aside className="io-pane" aria-label="AI Bug Finder and output console">
          <div
            className={`bug-finder-section ${bugFinderCollapsed ? "collapsed" : ""} ${
              isDebuggingAi ? "ai-debugging-active" : ""
            }`.trim()}
          >
            <div className="pane-header bug-finder-header">
              <button
                type="button"
                className="bug-finder-toggle-btn"
                onClick={() => setBugFinderCollapsed((prev) => !prev)}
                aria-expanded={!bugFinderCollapsed}
              >
                {bugFinderCollapsed ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
                <Bug size={14} color="#fbbf24" />
                <span className="bug-finder-title-text">Bug Finder &amp; Debugger</span>
              </button>

              <div className="bug-finder-status-pills">
                {bugReport && (
                  <>
                    <span
                      className={`badge ${
                        bugReport.clean ? "badge-success" : "badge-warn"
                      }`}
                    >
                      {bugReport.clean
                        ? "Clean"
                        : `${bugReport.bug_count} ${bugReport.bug_count === 1 ? "Bug" : "Bugs"}`}
                    </span>
                    {typeof bugReport.score === "number" && (
                      <span
                        className={`bug-health-pill ${
                          bugReport.score >= 90
                            ? "good"
                            : bugReport.score >= 60
                            ? "warn"
                            : "bad"
                        }`}
                        title="Static, logic, and security code health score"
                      >
                        Health {bugReport.score}%
                      </span>
                    )}
                  </>
                )}
                <button
                  type="button"
                  className={`bug-mode-pill ${debugMode === "deep" ? "deep" : ""}`}
                  onClick={() => {
                    const nextMode = debugMode === "deep" ? "standard" : "deep";
                    setDebugMode(nextMode);
                    if (bugReport) {
                      void handleFindBugs(undefined, nextMode);
                    }
                  }}
                  title="Switch between Deep Scan (logic, security, style & performance) and Standard compiler scan"
                >
                  {debugMode === "deep" ? "Deep Mode" : "Standard"}
                </button>
              </div>
            </div>

            {!bugFinderCollapsed && (
              <div className="bug-finder-body">
                <div className="bug-finder-controls-stack">
                  <div className="bug-finder-header-actions">
                    <button
                      type="button"
                      className="bug-action-scan-btn"
                      onClick={() => void handleFindBugs()}
                      disabled={isScanningBugs || isDebuggingAi}
                      title="Scan code for syntax, logic, security, or runtime bugs"
                    >
                      {isScanningBugs ? (
                        <Loader2 size={14} className="spin" />
                      ) : (
                        <Bug size={14} />
                      )}
                      {isScanningBugs ? "Scanning..." : "Find Bugs"}
                    </button>

                    {!isReadOnly && (
                      <button
                        type="button"
                        className="btn-ai-debug bug-action-ai-btn"
                        onClick={() => void handleDebugWithAi()}
                        disabled={isDebuggingAi || isScanningBugs}
                        title="Automatically find and debug every problem in this code"
                      >
                        {isDebuggingAi ? (
                          <Loader2 size={14} className="spin" />
                        ) : (
                          <Sparkles size={14} />
                        )}
                        {isDebuggingAi ? "Debugging..." : "Debug with AI"}
                      </button>
                    )}
                  </div>

                  {!isReadOnly && (
                    <div className="bug-instruction-row">
                      <input
                        type="text"
                        className="bug-instruction-input"
                        value={debugInstruction}
                        onChange={(e) => setDebugInstruction(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && debugInstruction.trim()) {
                            e.preventDefault();
                            void handleDebugWithAi();
                          }
                        }}
                        placeholder="Optional AI fix instruction (e.g. fix zero division or bare except)..."
                        aria-label="Guided AI debugging instruction"
                      />
                      {debugInstruction.trim() && (
                        <button
                          type="button"
                          className="btn-ai-debug bug-instruction-apply-btn"
                          onClick={() => void handleDebugWithAi()}
                          disabled={isDebuggingAi || isScanningBugs}
                        >
                          <Wand2 size={13} />
                          Apply
                        </button>
                      )}
                    </div>
                  )}
                </div>

                {aiFixSummary && (
                  <div
                    className={`ai-debug-success-card ${
                      !aiFixSummary.fixed && !aiFixSummary.clean ? "notice" : ""
                    }`.trim()}
                  >
                    <div className="ai-debug-head-bar">
                      <div className="ai-debug-success-head">
                        <Wand2
                          size={14}
                          color={
                            !aiFixSummary.fixed && !aiFixSummary.clean
                              ? "#fbbf24"
                              : "var(--accent-emerald)"
                          }
                        />
                        <strong>
                          {!aiFixSummary.fixed && !aiFixSummary.clean
                            ? !(aiFixSummary.fixed_code || "").trim()
                              ? "No Code Detected"
                              : "AI Debugger Notice"
                            : "AI Debugger Applied Fix"}
                        </strong>
                      </div>
                      <div className="ai-debug-meta-row">
                        {aiFixSummary.confidence && (
                          <span className="bug-meta-chip">
                            {aiFixSummary.confidence.toUpperCase()} CONFIDENCE
                          </span>
                        )}
                        {typeof aiFixSummary.passes === "number" && (
                          <span className="bug-meta-chip">
                            {aiFixSummary.passes} {aiFixSummary.passes === 1 ? "Pass" : "Passes"}
                          </span>
                        )}
                        {typeof aiFixSummary.score_before === "number" &&
                          typeof aiFixSummary.score_after === "number" && (
                            <span className="bug-meta-chip">
                              {aiFixSummary.score_before}% → {aiFixSummary.score_after}%
                            </span>
                          )}
                      </div>
                    </div>
                    <div className="ai-debug-success-desc">{aiFixSummary.explanation}</div>
                    {aiFixSummary.changes.length > 0 && (
                      <ul className="ai-debug-changes-list">
                        {aiFixSummary.changes.map((chg, idx) => (
                          <li key={`chg-${idx}`}>{chg}</li>
                        ))}
                      </ul>
                    )}
                    <div className="ai-debug-actions-row">
                      {aiFixSummary.diff_hunks && aiFixSummary.diff_hunks.length > 0 && (
                        <button
                          type="button"
                          className="console-action-btn"
                          onClick={() => setShowDiffPreview((prev) => !prev)}
                        >
                          {showDiffPreview ? "Hide Diff" : "View Diff"}
                        </button>
                      )}
                      {preFixCode !== null && !isReadOnly && (
                        <button
                          type="button"
                          className="console-action-btn"
                          onClick={handleUndoAiFix}
                          title="Revert AI changes back to previous code"
                        >
                          <RotateCcw size={12} />
                          Undo Fix
                        </button>
                      )}
                      <button
                        type="button"
                        className="console-action-btn"
                        onClick={() => void handleRun()}
                        disabled={isRunning}
                        title="Run repaired code immediately"
                      >
                        <Play size={12} />
                        Run Fixed Code
                      </button>
                    </div>
                    {showDiffPreview &&
                      aiFixSummary.diff_hunks &&
                      aiFixSummary.diff_hunks.length > 0 && (
                        <pre className="ai-debug-diff-box" aria-label="AI fix unified diff">
                          {aiFixSummary.diff_hunks.map((hunk, i) => (
                            <div
                              key={`dh-${i}`}
                              className={`diff-line diff-line-${hunk.type}`}
                            >
                              <span className="diff-marker">
                                {hunk.type === "add"
                                  ? "+"
                                  : hunk.type === "del"
                                  ? "-"
                                  : hunk.type === "hunk"
                                  ? "@"
                                  : " "}
                              </span>
                              <span>{hunk.text}</span>
                            </div>
                          ))}
                        </pre>
                      )}
                  </div>
                )}

                {!bugReport ? (
                  <div className="bug-finder-empty">
                    <span>
                      Click <strong>Find Bugs</strong> for deep static, logic, security &amp; runtime
                      inspection — then click <strong>Debug with AI</strong> to auto-repair with
                      line-level diff verification.
                    </span>
                  </div>
                ) : bugReport.clean ? (
                  <div className="bug-finder-clean-row">
                    <Check size={15} color="var(--accent-emerald)" />
                    <span>{bugReport.summary}</span>
                  </div>
                ) : (
                  (() => {
                    const filteredBugs = bugReport.bugs.filter((b) => {
                      if (bugFilter === "all") return true;
                      if (bugFilter === "error" || bugFilter === "warning" || bugFilter === "info") {
                        return b.severity === bugFilter;
                      }
                      return (b.category ?? "runtime") === bugFilter;
                    });
                    const categoryKeys = Array.from(
                      new Set(bugReport.bugs.map((b) => b.category || "runtime"))
                    );
                    return (
                      <div className="bug-list-stack">
                        <div className="bug-filter-row" role="tablist" aria-label="Filter bugs">
                          <button
                            type="button"
                            className={`bug-filter-chip ${bugFilter === "all" ? "active" : ""}`}
                            onClick={() => setBugFilter("all")}
                          >
                            All ({bugReport.bugs.length})
                          </button>
                          {categoryKeys.map((cat) => {
                            const cnt = bugReport.bugs.filter(
                              (b) => (b.category || "runtime") === cat
                            ).length;
                            return (
                              <button
                                key={cat}
                                type="button"
                                className={`bug-filter-chip ${bugFilter === cat ? "active" : ""}`}
                                onClick={() => setBugFilter(cat)}
                              >
                                {cat} ({cnt})
                              </button>
                            );
                          })}
                        </div>
                        {filteredBugs.map((bug) => (
                          <div key={bug.id} className={`bug-item-card ${bug.severity}`}>
                            <div className="bug-item-top">
                              <div className="bug-item-badges">
                                <span
                                  className={`badge ${
                                    bug.severity === "warning"
                                      ? "badge-warn"
                                      : bug.severity === "info"
                                      ? "badge-neutral"
                                      : "badge-error"
                                  }`}
                                >
                                  {bug.kind}
                                </span>
                                {bug.category && (
                                  <span className="bug-category-chip">{bug.category}</span>
                                )}
                              </div>
                              <div className="bug-item-actions">
                                {bug.line !== null && (
                                  <button
                                    type="button"
                                    className="bug-line-pill"
                                    onClick={() => jumpToEditorLine(bug.line)}
                                    title={`Jump to line ${bug.line} in editor`}
                                  >
                                    Line {bug.line}
                                  </button>
                                )}
                                {!isReadOnly && bug.auto_fixable !== false && (
                                  <button
                                    type="button"
                                    className="bug-fix-single-btn"
                                    onClick={() => void handleDebugWithAi([bug.id])}
                                    disabled={isDebuggingAi || isScanningBugs}
                                    title="Auto-fix this specific bug"
                                  >
                                    Fix
                                  </button>
                                )}
                              </div>
                            </div>
                            {bug.code_snippet && (
                              <code className="bug-snippet-preview">{bug.code_snippet}</code>
                            )}
                            <div className="bug-item-message">{bug.message}</div>
                            <div className="bug-item-suggestion">{bug.suggestion}</div>
                          </div>
                        ))}
                        {!isReadOnly && (
                          <button
                            type="button"
                            className="btn-ai-debug full-width"
                            onClick={() => void handleDebugWithAi()}
                            disabled={isDebuggingAi || isScanningBugs}
                          >
                            {isDebuggingAi ? (
                              <Loader2 size={14} className="spin" />
                            ) : (
                              <Sparkles size={14} />
                            )}
                            {isDebuggingAi
                              ? "AI is running multi-pass debugging..."
                              : "Auto-Debug All Issues"}
                          </button>
                        )}
                      </div>
                    );
                  })()
                )}
              </div>
            )}
          </div>

          <div className="output-section">
            <div className="pane-header output-pane-header">
              <span className="output-header-left">
                <TerminalSquare size={14} color="var(--accent-cyan)" />
                <span>Output</span>
                {statusBadge()}
              </span>

              <div className="output-header-actions">
                {!isRunning && (
                  <button
                    type="button"
                    onClick={handleOpenBatchInputModal}
                    className="console-action-btn"
                    title="Provide custom stdin lines before running"
                  >
                    <TerminalSquare size={13} />
                    Inputs
                  </button>
                )}

                {((result?.images && result.images.length > 0) || Boolean(result?.html_preview)) && (
                  <div className="output-view-tabs" role="tablist" aria-label="Output view">
                    <button
                      type="button"
                      role="tab"
                      aria-selected={outputTab === "all"}
                      className={`output-tab-btn ${outputTab === "all" ? "active" : ""}`}
                      onClick={() => setOutputTab("all")}
                    >
                      All
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={outputTab === "console"}
                      className={`output-tab-btn ${outputTab === "console" ? "active" : ""}`}
                      onClick={() => setOutputTab("console")}
                    >
                      Console
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={outputTab === "plots"}
                      className={`output-tab-btn ${outputTab === "plots" ? "active" : ""}`}
                      onClick={() => setOutputTab("plots")}
                    >
                      {result?.html_preview
                        ? "Preview"
                        : `Visuals (${result?.images?.length ?? 0})`}
                    </button>
                  </div>
                )}

                <button
                  type="button"
                  onClick={() => void handleCopyOutput()}
                  disabled={!result}
                  className="console-action-btn"
                  style={{
                    color: copiedOutput ? "var(--accent-emerald)" : "var(--text-secondary)",
                    opacity: result ? 1 : 0.45,
                  }}
                >
                  {copiedOutput ? <Check size={13} /> : <Copy size={13} />}
                  {copiedOutput ? "Copied" : "Copy"}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setResult(null);
                    setHtmlConsoleLogs([]);
                    setInspectedPlot(null);
                  }}
                  className="console-action-btn"
                >
                  <Eraser size={13} />
                  Clear
                </button>
              </div>
            </div>

            <div className="output-body">
              {result?.missing_package && !dismissedMissingLib && (
                <div className="missing-lib-prompt">
                  <div className="missing-lib-head">
                    <Package size={17} color="#fbbf24" />
                    <div>
                      <strong>
                        Library &lsquo;{result.missing_library ?? result.missing_package}&rsquo; is not present
                      </strong>
                      <div className="missing-lib-sub">
                        Do you want to load and download{" "}
                        <code>{result.missing_package}</code> now?
                      </div>
                    </div>
                  </div>
                  <div className="missing-lib-actions">
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={isInstallingLib}
                      onClick={() => void handleLoadMissingLibrary(result.missing_package!)}
                    >
                      {isInstallingLib ? (
                        <Loader2 size={14} className="spin" />
                      ) : (
                        <Download size={14} />
                      )}
                      {isInstallingLib ? "Downloading..." : "Yes, Download & Run"}
                    </button>
                    <button
                      type="button"
                      className="btn"
                      disabled={isInstallingLib}
                      onClick={() => setDismissedMissingLib(true)}
                    >
                      No
                    </button>
                  </div>
                </div>
              )}

              {isRunning ? (
                <div className="console-stack">
                  <div className="live-terminal-bar">
                    <span className="live-pulse-dot" />
                    <span>
                      {executionPhase === "installing"
                        ? "Auto-loading missing library & retrying..."
                        : executionPhase === "compiling"
                          ? `Compiling ${currentSpec?.name ?? "program"}...`
                          : "Running — Interactive Terminal Active"}
                    </span>
                    <button
                      type="button"
                      className="console-action-btn"
                      style={{ marginLeft: "auto", color: "#f87171" }}
                      onClick={handleStopRun}
                    >
                      <Square size={12} />
                      Stop
                    </button>
                  </div>

                  {liveStdout && (
                    <section className="console-section console-stdout">
                      <div className="console-section-head">
                        <TerminalSquare size={13} />
                        <span>Live Console</span>
                      </div>
                      <TerminalOutput text={liveStdout} />
                    </section>
                  )}

                  {liveStderr && (
                    <section className="console-section console-stderr">
                      <div className="console-section-head">
                        <AlertTriangle size={13} />
                        <span>Standard Error</span>
                      </div>
                      <TerminalOutput text={liveStderr} className="console-pre output-stderr" />
                    </section>
                  )}

                  {executionPhase !== "compiling" && (
                    <form className="live-stdin-form" onSubmit={handleSendLiveStdin}>
                      <span className="live-stdin-prompt">&gt;</span>
                      <input
                        type="text"
                        className="live-stdin-input"
                        value={terminalInput}
                        onChange={(e) => setTerminalInput(e.target.value)}
                        placeholder="Type program input and press Enter..."
                        aria-label="Interactive program input"
                        autoFocus
                      />
                      <button type="submit" className="btn btn-primary live-stdin-send-btn">
                        <Send size={13} />
                        Send
                      </button>
                      <button
                        type="button"
                        className="console-action-btn"
                        onClick={() => execStreamRef.current?.sendEof()}
                        title="Send End-of-Input (Ctrl+D)"
                      >
                        EOF
                      </button>
                    </form>
                  )}
                  <div ref={liveTerminalEndRef} />
                </div>
              ) : !result ? (
                <div className="output-empty-card">
                  <div className="output-empty-icon">
                    <TerminalSquare size={22} color="var(--accent-cyan)" />
                  </div>
                  <div>
                    <div className="output-empty-title">Ready to Compile &amp; Execute</div>
                    <div className="output-empty">
                      Click <strong>Run Code</strong> or press <strong>Ctrl/Cmd + Enter</strong>.
                      Terminal logs, diagnostics, and charts appear here.
                    </div>
                  </div>
                </div>
              ) : (
                <div className="console-stack">
                  <div className="output-telemetry-bar">
                    <div className="telemetry-left">
                      <span
                        className={`telemetry-dot ${
                          result.status === "success"
                            ? "ok"
                            : result.status === "compile_error" || result.status === "timeout"
                              ? "warn"
                              : "err"
                        }`}
                      />
                      <span className="telemetry-status">
                        {result.status === "success"
                          ? "Completed"
                          : result.status === "compile_error"
                            ? "Compilation Failed"
                            : result.status === "timeout"
                              ? "Timed Out"
                              : "Runtime Error"}
                      </span>
                      {result.exit_code !== null && (
                        <span className="telemetry-chip">exit {result.exit_code}</span>
                      )}
                    </div>
                    <div className="telemetry-right">
                      {result.images && result.images.length > 0 && (
                        <span className="telemetry-chip plots">
                          <BarChart3 size={11} />
                          {result.images.length} {result.images.length === 1 ? "Plot" : "Plots"}
                        </span>
                      )}
                      {result.duration_ms > 0 && (
                        <span className="telemetry-chip">
                          <Clock size={11} />
                          {result.duration_ms} ms
                        </span>
                      )}
                    </div>
                  </div>

                  {outputTab !== "plots" &&
                    result.auto_installed_packages &&
                    result.auto_installed_packages.length > 0 && (
                      <div className="lib-status-ok" style={{ marginBottom: 8 }}>
                        Auto-loaded missing libraries:{" "}
                        <strong>{result.auto_installed_packages.join(", ")}</strong>
                      </div>
                    )}

                  {outputTab !== "plots" && result.status === "timeout" && (
                    <div className="missing-lib-prompt" style={{ marginBottom: 10 }}>
                      <div className="missing-lib-head">
                        <Clock size={17} color="#fbbf24" />
                        <div>
                          <strong>Heavy workload hit timeout</strong>
                          <div className="missing-lib-sub">
                            Complex C++, Java, Go, or ML runs can take longer on cloud CPUs. Retry with maximum 240s compute budget?
                          </div>
                        </div>
                      </div>
                      <div className="missing-lib-actions">
                        <button
                          type="button"
                          className="btn btn-primary"
                          onClick={() => {
                            setHeavyComputeMode(true);
                            void runWithStdin(rawInputText, undefined, 240);
                          }}
                        >
                          <Zap size={14} />
                          Retry with 240s Heavy Compute
                        </button>
                      </div>
                    </div>
                  )}

                  {outputTab !== "plots" &&
                    result.missing_data_file &&
                    !dismissedMissingDataFile && (
                      <div className="missing-lib-prompt" style={{ marginBottom: 10 }}>
                        <div className="missing-lib-head">
                          {isImageFileName(result.missing_data_file) ? (
                            <ImageIcon size={17} color="var(--accent-cyan)" />
                          ) : (
                            <FileText size={17} color="var(--accent-cyan)" />
                          )}
                          <div>
                            <strong>
                              {isImageFileName(result.missing_data_file) ? "Image" : "Dataset"} &ldquo;{resolveTargetDataFileName(result.missing_data_file)}&rdquo; not found
                            </strong>
                            <div className="missing-lib-sub">
                              Upload the dataset or image file (CSV, JSON, TXT, Excel, PNG/JPG/WEBP, etc.) from your device and re-run automatically.
                            </div>
                          </div>
                        </div>
                        <input
                          ref={missingDataFileInputRef}
                          type="file"
                          style={{ display: "none" }}
                          onChange={(e) => {
                            const selected = e.target.files?.[0];
                            const expected = result.missing_data_file;
                            e.target.value = "";
                            if (selected && expected) {
                              void handleUploadMissingDataFile(expected, selected);
                            }
                          }}
                        />
                        <div className="missing-lib-actions">
                          <button
                            type="button"
                            className="btn btn-primary"
                            disabled={uploadingDataFile}
                            onClick={() => missingDataFileInputRef.current?.click()}
                          >
                            {uploadingDataFile ? (
                              <Loader2 size={14} className="spin" />
                            ) : (
                              <Upload size={14} />
                            )}
                            {uploadingDataFile ? "Uploading..." : "Upload File & Run"}
                          </button>
                          <button
                            type="button"
                            className="btn"
                            onClick={() => setDismissedMissingDataFile(true)}
                          >
                            Dismiss
                          </button>
                        </div>
                      </div>
                    )}

                  {outputTab !== "plots" && result.compile_output && (
                    <section className="console-section console-compile">
                      <div className="console-section-head">
                        <AlertTriangle size={13} />
                        <span>Compiler Diagnostics</span>
                      </div>
                      <pre className="console-pre output-compile">{result.compile_output}</pre>
                    </section>
                  )}

                  {outputTab !== "plots" && (result.stdout || htmlConsoleLogs.length > 0) && (
                    <section className="console-section console-stdout">
                      <div className="console-section-head">
                        <TerminalSquare size={13} />
                        <span>{result.html_preview ? "Browser Console Output" : "Standard Output"}</span>
                      </div>
                      <TerminalOutput
                        text={
                          htmlConsoleLogs.length > 0
                            ? htmlConsoleLogs.join("\n")
                            : result.stdout
                        }
                      />
                    </section>
                  )}

                  {outputTab !== "console" && result.html_preview && (
                    <section className="console-section console-visuals">
                      <div className="html-preview-card">
                        <div className="output-image-header">
                          <span className="output-image-title">
                            <Eye size={13} color="var(--accent-cyan)" />
                            Live HTML Preview
                          </span>
                        </div>
                        <iframe
                          title="HTML Output Preview"
                          className="html-preview-frame"
                          sandbox="allow-scripts"
                          srcDoc={buildHtmlPreviewSrcDoc(result.html_preview)}
                        />
                      </div>
                    </section>
                  )}

                  {outputTab !== "console" && result.images && result.images.length > 0 && (
                    <section className="console-section console-visuals">
                      <div className="console-section-head">
                        <BarChart3 size={13} />
                        <span>Rendered Visuals ({result.images.length})</span>
                      </div>
                      <div className="output-images-grid">
                        {result.images.map((src, idx) => (
                          <div key={`fig-${idx}`} className="output-image-card">
                            <div className="output-image-header">
                              <span className="output-image-title">
                                <BarChart3 size={13} color="var(--accent-cyan)" />
                                Figure {idx + 1}
                              </span>
                              <div className="output-image-actions">
                                <button
                                  type="button"
                                  className="output-image-btn"
                                  onClick={() => setInspectedPlot({ src, index: idx })}
                                  title="Inspect full size"
                                >
                                  <Maximize2 size={12} />
                                  Expand
                                </button>
                                <a
                                  href={src}
                                  download={`${title.replace(/[^a-z0-9-_]+/gi, "_") || "plot"}-fig-${idx + 1}.png`}
                                  className="output-image-download"
                                  title="Download PNG"
                                >
                                  <Download size={12} />
                                  PNG
                                </a>
                              </div>
                            </div>
                            <button
                              type="button"
                              className="output-plot-trigger"
                              onClick={() => setInspectedPlot({ src, index: idx })}
                              title="Click to inspect full resolution plot"
                            >
                              <img
                                src={src}
                                alt={`Program output figure ${idx + 1}`}
                                className="output-plot-img"
                              />
                            </button>
                          </div>
                        ))}
                      </div>
                    </section>
                  )}

                  {outputTab !== "plots" && result.stderr && (
                    <section className="console-section console-stderr">
                      <div className="console-section-head">
                        <AlertTriangle size={13} />
                        <span>Standard Error</span>
                      </div>
                      <TerminalOutput text={result.stderr} className="console-pre output-stderr" />
                    </section>
                  )}

                  {outputTab === "console" &&
                    !result.compile_output &&
                    !result.stdout &&
                    !result.stderr && (
                      <div className="output-empty">
                        No text was written to stdout or stderr (check the Visuals tab).
                      </div>
                    )}

                  {!result.compile_output &&
                    !result.stdout &&
                    !result.stderr &&
                    !result.html_preview &&
                    !(result.images && result.images.length > 0) && (
                      <div className="output-empty">(Program finished cleanly with no output)</div>
                    )}
                </div>
              )}
            </div>
          </div>
        </aside>
      </div>
      </div>

      {pendingInputPrompts && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Program runtime input"
          onClick={() => setPendingInputPrompts(null)}
        >
          <form
            className="interactive-input-modal"
            onClick={(e) => e.stopPropagation()}
            onSubmit={(e) => {
              e.preventDefault();
              const payload = rawInputMode
                ? rawInputText
                : inputValues.join("\n") + "\n";
              setPendingInputPrompts(null);
              void runWithStdin(payload);
            }}
          >
            <div className="interactive-input-head">
              <div className="interactive-input-title">
                <TerminalSquare size={16} color="var(--accent-cyan)" />
                <div>
                  <strong>Program Requests User Input</strong>
                  <div className="interactive-input-sub">
                    Enter values for this {currentSpec?.name ?? "program"} run
                  </div>
                </div>
              </div>
              <div className="interactive-input-head-actions">
                <button
                  type="button"
                  className="console-action-btn"
                  onClick={() => {
                    if (!rawInputMode) {
                      setRawInputText(inputValues.join("\n"));
                    }
                    setRawInputMode((prev) => !prev);
                  }}
                >
                  {rawInputMode ? "Field Mode" : "Multi-line"}
                </button>
                <button
                  type="button"
                  className="arrow-nav-btn"
                  onClick={() => setPendingInputPrompts(null)}
                  aria-label="Cancel input"
                >
                  <X size={15} />
                </button>
              </div>
            </div>

            {rawInputMode ? (
              <textarea
                className="interactive-input-textarea"
                rows={4}
                value={rawInputText}
                onChange={(e) => setRawInputText(e.target.value)}
                placeholder="Enter each input on a new line..."
                autoFocus
              />
            ) : (
              <div className="interactive-input-fields">
                {pendingInputPrompts.map((p, idx) => (
                  <label key={p.id} className="interactive-input-field">
                    <span>{p.label}</span>
                    <input
                      type="text"
                      value={inputValues[idx] ?? ""}
                      onChange={(e) => {
                        const val = e.target.value;
                        setInputValues((prev) => {
                          const next = [...prev];
                          next[idx] = val;
                          return next;
                        });
                      }}
                      placeholder={`Value #${idx + 1}`}
                      autoFocus={idx === 0}
                    />
                  </label>
                ))}
              </div>
            )}

            <div className="interactive-input-footer">
              <button
                type="button"
                className="btn"
                onClick={() => {
                  setPendingInputPrompts(null);
                  void runWithStdin("");
                }}
              >
                Run Without Input
              </button>
              <button type="submit" className="btn btn-primary">
                <Play size={14} />
                Run with Input
              </button>
            </div>
          </form>
        </div>
      )}

      {pendingDataFilePrompts && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Upload required dataset files"
          onClick={() => setPendingDataFilePrompts(null)}
        >
          <form
            className="interactive-input-modal"
            onClick={(e) => e.stopPropagation()}
            onSubmit={(e) => {
              e.preventDefault();
              const uploadedList = Object.values(queuedDataFiles);
              const nextFiles = mergeDataFiles(dataFiles, uploadedList);
              setDataFiles(nextFiles);
              setPendingDataFilePrompts(null);
              setQueuedDataFiles({});
              void runWithStdin("", code, undefined, nextFiles);
            }}
          >
            <div className="interactive-input-head">
              <div className="interactive-input-title">
                <Upload size={16} color="var(--accent-cyan)" />
                <div>
                  <strong>Upload Dataset or Image from Your Device</strong>
                  <div className="interactive-input-sub">
                    Your code references{" "}
                    {pendingDataFilePrompts.length === 1
                      ? "a local file or image"
                      : `${pendingDataFilePrompts.length} local files or images`}{" "}
                    not yet attached to this project
                  </div>
                </div>
              </div>
              <div className="interactive-input-head-actions">
                <button
                  type="button"
                  className="arrow-nav-btn"
                  onClick={() => setPendingDataFilePrompts(null)}
                  aria-label="Close"
                >
                  <X size={15} />
                </button>
              </div>
            </div>

            <div className="interactive-input-fields">
              {pendingDataFilePrompts.map((ref) => {
                const staged = queuedDataFiles[ref.targetName];
                const stagedImgSrc = staged ? getDataFileImagePreviewSrc(staged) : null;
                const expectsImage = isImageFileName(ref.targetName);
                return (
                  <div key={ref.targetName} className="interactive-input-field">
                    <span
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 8,
                      }}
                    >
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                        {expectsImage ? (
                          <ImageIcon size={13} color="var(--accent-cyan)" />
                        ) : (
                          <FileText size={13} color="var(--accent-cyan)" />
                        )}
                        <span>
                          Expected: <code>{ref.targetName}</code>
                          {ref.rawRef !== ref.targetName && (
                            <span style={{ opacity: 0.72, fontSize: "0.75rem", marginLeft: 6 }}>
                              (from <code>{ref.rawRef}</code>)
                            </span>
                          )}
                        </span>
                      </span>
                      {staged && (
                        <span
                          style={{
                            display: "inline-flex",
                            alignItems: "center",
                            gap: 4,
                            color: "#34d399",
                            fontSize: "0.74rem",
                            fontWeight: 600,
                          }}
                        >
                          <Check size={12} />
                          Ready
                        </span>
                      )}
                    </span>
                    {stagedImgSrc && (
                      <div className="data-file-image-preview" style={{ marginBottom: 4 }}>
                        <img
                          src={stagedImgSrc}
                          alt={ref.targetName}
                          className="data-file-image-thumb"
                        />
                        <span className="interactive-input-sub">
                          Image loaded &bull; ~{Math.max(1, Math.round((staged.content.length * 0.75) / 1024))} KB
                        </span>
                      </div>
                    )}
                    <label
                      className="btn"
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: 8,
                        cursor: "pointer",
                        justifyContent: "center",
                      }}
                    >
                      <Upload size={14} />
                      <span>
                        {staged
                          ? `Replace "${ref.targetName}" (${Math.max(1, Math.round(staged.content.length / 1024))} KB loaded)`
                          : expectsImage
                            ? `Choose image "${ref.targetName}" from device...`
                            : `Choose "${ref.targetName}" from device...`}
                      </span>
                      <input
                        type="file"
                        style={{ display: "none" }}
                        onChange={(ev) => {
                          const f = ev.target.files?.[0];
                          ev.target.value = "";
                          if (!f) return;
                          void readBrowserDataFile(f, ref.targetName)
                            .then((loaded) => {
                              setQueuedDataFiles((prev) => ({
                                ...prev,
                                [ref.targetName]: {
                                  name: loaded.name,
                                  content: loaded.content,
                                },
                              }));
                            })
                            .catch((err) => {
                              setErrorBanner(
                                err instanceof Error
                                  ? err.message
                                  : `Could not read '${f.name}'.`
                              );
                            });
                        }}
                      />
                    </label>
                  </div>
                );
              })}
            </div>

            <div className="interactive-input-sub">
              Uploaded datasets &amp; images are saved in your project Data Files (max 3 MB each) and local paths like{" "}
              <code>C:\Users\...\image.png</code> automatically map to the uploaded file.
            </div>

            <div className="interactive-input-footer">
              <button
                type="button"
                className="btn"
                onClick={() => {
                  setPendingDataFilePrompts(null);
                  setQueuedDataFiles({});
                  void runWithStdin("", code);
                }}
              >
                Run Without Uploading
              </button>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={Object.keys(queuedDataFiles).length === 0}
              >
                <Play size={14} />
                Upload &amp; Run Code
              </button>
            </div>
          </form>
        </div>
      )}

      {inspectedPlot && (
        <div
          className="modal-backdrop plot-lightbox-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={`Figure ${inspectedPlot.index + 1} inspector`}
          onClick={() => setInspectedPlot(null)}
        >
          <div className="plot-lightbox-card" onClick={(e) => e.stopPropagation()}>
            <div className="plot-lightbox-header">
              <div className="plot-lightbox-title">
                <BarChart3 size={16} color="var(--accent-cyan)" />
                <span>Figure {inspectedPlot.index + 1} — High Resolution Preview</span>
              </div>
              <div className="plot-lightbox-actions">
                <a
                  href={inspectedPlot.src}
                  download={`${title.replace(/[^a-z0-9-_]+/gi, "_") || "plot"}-fig-${inspectedPlot.index + 1}.png`}
                  className="btn"
                >
                  <Download size={14} />
                  Download PNG
                </a>
                <button
                  type="button"
                  className="arrow-nav-btn"
                  onClick={() => setInspectedPlot(null)}
                  aria-label="Close figure preview"
                >
                  <X size={16} />
                </button>
              </div>
            </div>
            <div className="plot-lightbox-body">
              <img
                src={inspectedPlot.src}
                alt={`Expanded figure ${inspectedPlot.index + 1}`}
                className="plot-lightbox-img"
              />
            </div>
          </div>
        </div>
      )}

      {currentSpec && (
        <LibrariesModal
          isOpen={isLibrariesOpen}
          language={currentSpec}
          packagesState={packagesState}
          onClose={() => setIsLibrariesOpen(false)}
          onPackagesUpdated={(next) => setPackagesState(next)}
          onInsertSnippet={
            currentSpec.id === "html" && !isReadOnly
              ? (snippet) => {
                  const resolvedSnippet = API_BASE
                    ? snippet.replace(/\/api\/html\/vendor\//g, `${API_BASE}/api/html/vendor/`)
                    : snippet;
                  setCode((prev) => {
                    if (prev.includes(resolvedSnippet.trim())) return prev;
                    if (/<\/head>/i.test(prev)) {
                      return prev.replace(/<\/head>/i, (m) => `  ${resolvedSnippet}\n${m}`);
                    }
                    if (/<head\b[^>]*>/i.test(prev)) {
                      return prev.replace(/<head\b[^>]*>/i, (m) => `${m}\n  ${resolvedSnippet}`);
                    }
                    return `${resolvedSnippet}\n${prev}`;
                  });
                }
              : undefined
          }
        />
      )}
    </div>
  );
}
