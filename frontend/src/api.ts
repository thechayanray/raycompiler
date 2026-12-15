import type {
  AdminOverviewResponse,
  AdminUserDetailResponse,
  AiDebugFixResponse,
  BugAnalysisResponse,
  ChatMessage,
  ChatMessagesResponse,
  ChatRoomSummary,
  CloudWorkspaceState,
  DataFile,
  ExecutionResult,
  ForgotPasswordResponse,
  FriendDetailResponse,
  FriendsState,
  LanguageSpec,
  NotificationsSummary,
  PackagesResponse,
  ProfileState,
  Project,
  ProjectVisibility,
  PublicAccessMode,
  ThemeMode,
  UserSearchResult,
} from "./types";

export const API_BASE = (
  (import.meta.env.VITE_API_BASE as string | undefined) || ""
)
  .trim()
  .replace(/\/+$/, "");

const SESSION_TOKEN_KEY = "ray-compiler-session-token";
const ADMIN_TOKEN_KEY = "ray-compiler-admin-token";

function readToken(key: string): string {
  try {
    return window.localStorage.getItem(key) || "";
  } catch {
    return "";
  }
}

function writeToken(key: string, token: string | null | undefined): void {
  try {
    if (token) {
      window.localStorage.setItem(key, token);
    } else {
      window.localStorage.removeItem(key);
    }
  } catch {
    // Ignore storage failures in restricted browsing modes.
  }
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resolvedUrl = API_BASE && url.startsWith("/") ? `${API_BASE}${url}` : url;
  const sessionToken = readToken(SESSION_TOKEN_KEY);
  const adminToken = readToken(ADMIN_TOKEN_KEY);
  const extraAuthHeaders: Record<string, string> = {};
  if (sessionToken) extraAuthHeaders["X-Ray-Session"] = sessionToken;
  if (adminToken) extraAuthHeaders["X-Ray-Admin"] = adminToken;

  const fetchInit: RequestInit = {
    credentials: API_BASE ? "include" : "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...extraAuthHeaders,
      ...(init?.headers ?? {}),
    },
    ...init,
  };

  let response: Response;
  try {
    response = await fetch(resolvedUrl, fetchInit);
    if (response.status === 502 || response.status === 503 || response.status === 504) {
      await new Promise((resolve) => setTimeout(resolve, 1500));
      response = await fetch(resolvedUrl, fetchInit);
    }
  } catch (err) {
    // Retry once on transient socket/keep-alive resets before surfacing a network error.
    await new Promise((resolve) => setTimeout(resolve, 250));
    try {
      response = await fetch(resolvedUrl, fetchInit);
    } catch (retryErr) {
      const msg = retryErr instanceof Error ? retryErr.message : String(retryErr);
      if (err instanceof TypeError || /failed to fetch/i.test(msg)) {
        throw new Error(
          `Connection interrupted while calling ${url}. Please make sure the Ray Compiler server is running and try again.`
        );
      }
      throw retryErr;
    }
  }

  if (!response.ok) {
    const errBody = await response.json().catch(() => ({}));
    const message =
      typeof errBody?.detail === "string"
        ? errBody.detail
        : `Request failed with status ${response.status}`;
    throw new ApiError(message, response.status);
  }
  return response.json() as Promise<T>;
}

export async function fetchHealth(): Promise<{ status: string; engine_ready: boolean }> {
  return requestJson("/api/health");
}

export async function fetchLanguages(): Promise<LanguageSpec[]> {
  const data = await requestJson<{ languages: LanguageSpec[] }>("/api/languages");
  return data.languages;
}

export async function executeCode(payload: {
  language: string;
  code: string;
  stdin: string;
  theme?: ThemeMode;
  timeout_seconds?: number;
  auto_install?: boolean;
  args?: string[];
  data_files?: DataFile[];
}): Promise<ExecutionResult> {
  return requestJson<ExecutionResult>("/api/execute", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export interface ExecutionStreamHandle {
  sendStdin: (data: string) => void;
  sendEof: () => void;
  stop: () => void;
  close: () => void;
}

export function openExecutionStream(
  payload: {
    language: string;
    code: string;
    stdin: string;
    theme?: ThemeMode;
    timeout_seconds?: number;
    auto_install?: boolean;
    args?: string[];
    data_files?: DataFile[];
  },
  handlers: {
    onStatus?: (phase: "compiling" | "running" | "installing") => void;
    onChunk?: (stream: "stdout" | "stderr", text: string) => void;
    onDone: (result: ExecutionResult) => void;
    onFallbackNeeded?: () => void;
  }
): ExecutionStreamHandle {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = API_BASE
    ? `${API_BASE.replace(/^http(s?):/i, "ws$1:")}/api/ws/execute`
    : `${proto}//${window.location.host}/api/ws/execute`;
  const ws = new WebSocket(wsUrl);
  let settled = false;
  let opened = false;
  const connectTimer = window.setTimeout(() => {
    if (!opened && !settled) {
      settled = true;
      withClose();
      handlers.onFallbackNeeded?.();
    }
  }, 4000);

  const withClose = () => {
    window.clearTimeout(connectTimer);
    try {
      ws.close();
    } catch {
      // Ignore socket teardown errors.
    }
  };

  ws.onopen = () => {
    opened = true;
    window.clearTimeout(connectTimer);
    ws.send(
      JSON.stringify({
        type: "start",
        language: payload.language,
        code: payload.code,
        stdin: payload.stdin,
        theme: payload.theme ?? "dark",
        timeout_seconds: payload.timeout_seconds,
        auto_install: payload.auto_install ?? false,
        args: payload.args ?? [],
        data_files: payload.data_files ?? [],
      })
    );
  };

  ws.onmessage = (event) => {
    try {
      const msg = JSON.parse(String(event.data));
      if (
        msg.type === "status" &&
        (msg.phase === "compiling" || msg.phase === "running" || msg.phase === "installing")
      ) {
        handlers.onStatus?.(msg.phase);
      } else if (msg.type === "chunk" && typeof msg.text === "string") {
        handlers.onChunk?.(msg.stream === "stderr" ? "stderr" : "stdout", msg.text);
      } else if (msg.type === "done" && msg.result) {
        settled = true;
        window.clearTimeout(connectTimer);
        handlers.onDone(msg.result as ExecutionResult);
        ws.close();
      }
    } catch {
      // Ignore malformed frame
    }
  };

  ws.onerror = () => {
    window.clearTimeout(connectTimer);
    if (!opened && !settled) {
      settled = true;
      handlers.onFallbackNeeded?.();
    }
  };

  ws.onclose = () => {
    window.clearTimeout(connectTimer);
    if (!opened && !settled) {
      settled = true;
      handlers.onFallbackNeeded?.();
    } else if (!settled) {
      settled = true;
      handlers.onDone({
        status: "runtime_error",
        stdout: "",
        stderr: "Execution connection closed unexpectedly.",
        compile_output: "",
        exit_code: 1,
        duration_ms: 0,
        images: [],
      });
    }
  };

  return {
    sendStdin(data: string) {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "stdin", data }));
      }
    },
    sendEof() {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "eof" }));
      }
    },
    stop() {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "stop" }));
      } else if (ws.readyState === WebSocket.CONNECTING) {
        settled = true;
        withClose();
      }
    },
    close() {
      settled = true;
      withClose();
    },
  };
}

export async function analyzeCodeBugs(payload: {
  language: string;
  code: string;
  last_output?: string;
  mode?: "deep" | "standard";
}): Promise<BugAnalysisResponse> {
  return requestJson<BugAnalysisResponse>("/api/debug/analyze", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function debugCodeWithAi(payload: {
  language: string;
  code: string;
  last_output?: string;
  mode?: "deep" | "standard";
  instruction?: string;
  bug_ids?: string[];
}): Promise<AiDebugFixResponse> {
  return requestJson<AiDebugFixResponse>("/api/debug/fix", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchProjects(filters?: {
  language?: string;
  q?: string;
}): Promise<Project[]> {
  const params = new URLSearchParams();
  if (filters?.language && filters?.language !== "all") {
    params.set("language", filters.language);
  }
  if (filters?.q?.trim()) {
    params.set("q", filters.q.trim());
  }
  const suffix = params.toString() ? `?${params.toString()}` : "";
  const data = await requestJson<{ projects: Project[] }>(`/api/projects${suffix}`);
  return data.projects;
}

export async function createProject(payload: {
  title: string;
  language: string;
  code: string;
  stdin: string;
  data_files?: DataFile[];
  last_output: string;
  last_status: string;
  visibility?: ProjectVisibility;
  public_access?: PublicAccessMode;
}): Promise<Project> {
  const data = await requestJson<{ project: Project }>("/api/projects", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return data.project;
}

export async function updateProject(
  id: string,
  payload: Partial<{
    title: string;
    language: string;
    code: string;
    stdin: string;
    data_files: DataFile[];
    last_output: string;
    last_status: string;
    visibility: ProjectVisibility;
    public_access: PublicAccessMode;
  }>
): Promise<Project> {
  const data = await requestJson<{ project: Project }>(`/api/projects/${id}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
  return data.project;
}

export async function deleteProject(id: string): Promise<void> {
  await requestJson<{ deleted: boolean }>(`/api/projects/${id}`, {
    method: "DELETE",
  });
}

export async function fetchProfileState(): Promise<ProfileState> {
  const res = await requestJson<ProfileState>("/api/profile");
  if (res.session_token) {
    writeToken(SESSION_TOKEN_KEY, res.session_token);
  } else if (!res.active_profile) {
    writeToken(SESSION_TOKEN_KEY, null);
  }
  return res;
}

export async function createProfile(payload: {
  name: string;
  username: string;
  passkey: string;
  email: string;
  bio: string;
  preferred_language: string;
  avatar_color: string;
  avatar_image?: string;
}): Promise<ProfileState> {
  const res = await requestJson<ProfileState>("/api/profile", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (res.session_token) writeToken(SESSION_TOKEN_KEY, res.session_token);
  return res;
}

export async function loginProfile(payload: {
  username: string;
  passkey: string;
}): Promise<ProfileState> {
  const res = await requestJson<ProfileState>("/api/profile/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (res.session_token) writeToken(SESSION_TOKEN_KEY, res.session_token);
  return res;
}

export async function recoverProfilePasskey(payload: {
  username: string;
  recovery_code: string;
  new_passkey: string;
}): Promise<ProfileState> {
  const res = await requestJson<ProfileState>("/api/profile/recover", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (res.session_token) writeToken(SESSION_TOKEN_KEY, res.session_token);
  return res;
}

export async function switchProfileSession(
  sessionToken: string
): Promise<ProfileState> {
  const res = await requestJson<ProfileState>("/api/profile/switch", {
    method: "POST",
    body: JSON.stringify({ session_token: sessionToken }),
  });
  if (res.session_token) writeToken(SESSION_TOKEN_KEY, res.session_token);
  return res;
}

export async function logoutProfile(): Promise<ProfileState> {
  const res = await requestJson<ProfileState>("/api/profile/logout", {
    method: "POST",
  });
  writeToken(SESSION_TOKEN_KEY, null);
  return res;
}

export async function updateProfile(
  id: string,
  payload: Partial<{
    name: string;
    username: string;
    email: string;
    bio: string;
    preferred_language: string;
    avatar_color: string;
    avatar_image: string;
    new_passkey: string;
    current_passkey: string;
  }>
): Promise<ProfileState> {
  return requestJson<ProfileState>(`/api/profile/${id}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function verifyProfilePassword(
  oldPassword: string
): Promise<{ verified: boolean }> {
  return requestJson<{ verified: boolean }>("/api/profile/verify-password", {
    method: "POST",
    body: JSON.stringify({ old_password: oldPassword }),
  });
}

export async function changeProfilePassword(payload: {
  old_password: string;
  new_password: string;
}): Promise<ProfileState & { changed?: boolean; message?: string }> {
  return requestJson<ProfileState & { changed?: boolean; message?: string }>(
    "/api/profile/change-password",
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export async function sendForgotPasswordEmail(
  email: string
): Promise<ForgotPasswordResponse> {
  return requestJson<ForgotPasswordResponse>("/api/profile/forgot-password", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export async function fetchAccountWorkspace(): Promise<CloudWorkspaceState | null> {
  const data = await requestJson<{ workspace: CloudWorkspaceState | null }>(
    "/api/account/workspace"
  );
  return data.workspace;
}

export async function saveAccountWorkspace(payload: {
  last_view?: string;
  active_project_id?: string | null;
  clear_active_project?: boolean;
  draft_title?: string;
  draft_language?: string;
  draft_code?: string;
  draft_stdin?: string;
  draft_output?: string;
  draft_status?: string;
  theme?: ThemeMode;
}): Promise<CloudWorkspaceState> {
  const data = await requestJson<{ workspace: CloudWorkspaceState }>(
    "/api/account/workspace",
    {
      method: "PUT",
      body: JSON.stringify(payload),
    }
  );
  return data.workspace;
}

export async function fetchAdminStatus(): Promise<boolean> {
  const data = await requestJson<{ authenticated: boolean }>("/api/admin/status");
  return data.authenticated;
}

export async function loginAdminPortal(password: string): Promise<boolean> {
  const data = await requestJson<{ authenticated: boolean; admin_token?: string }>(
    "/api/admin/login",
    {
      method: "POST",
      body: JSON.stringify({ password }),
    }
  );
  if (data.admin_token) writeToken(ADMIN_TOKEN_KEY, data.admin_token);
  return data.authenticated;
}

export async function logoutAdminPortal(): Promise<void> {
  await requestJson("/api/admin/logout", { method: "POST" });
  writeToken(ADMIN_TOKEN_KEY, null);
}

export async function changeAdminPasswordApi(payload: {
  current_password: string;
  new_password: string;
}): Promise<{ updated: boolean; message: string }> {
  return requestJson("/api/admin/password", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchAdminOverview(): Promise<AdminOverviewResponse> {
  return requestJson<AdminOverviewResponse>("/api/admin/overview");
}

export async function fetchAdminUserDetail(
  userId: string
): Promise<AdminUserDetailResponse> {
  return requestJson<AdminUserDetailResponse>(`/api/admin/users/${userId}`);
}

export async function fetchAdminChatMessages(
  roomId: string
): Promise<ChatMessagesResponse> {
  return requestJson<ChatMessagesResponse>(`/api/admin/chats/${roomId}/messages`);
}

export async function impersonateUserAccount(userId: string): Promise<ProfileState> {
  const res = await requestJson<ProfileState>(`/api/admin/impersonate/${userId}`, {
    method: "POST",
  });
  if (res.session_token) writeToken(SESSION_TOKEN_KEY, res.session_token);
  return res;
}

export async function adminDeleteUserAccount(userId: string): Promise<void> {
  await requestJson(`/api/admin/users/${userId}`, { method: "DELETE" });
}

export async function deleteProfile(id: string): Promise<ProfileState> {
  const res = await requestJson<ProfileState>(`/api/profile/${id}`, {
    method: "DELETE",
  });
  writeToken(SESSION_TOKEN_KEY, null);
  return res;
}

export async function fetchPackages(language: string): Promise<PackagesResponse> {
  const params = new URLSearchParams({ language });
  return requestJson<PackagesResponse>(`/api/packages?${params.toString()}`);
}

export async function installPackage(
  language: string,
  pkg: string
): Promise<PackagesResponse> {
  return requestJson<PackagesResponse>("/api/packages/install", {
    method: "POST",
    body: JSON.stringify({ language, package: pkg }),
  });
}

export async function installAllPackages(language: string): Promise<PackagesResponse> {
  return requestJson<PackagesResponse>("/api/packages/install-all", {
    method: "POST",
    body: JSON.stringify({ language }),
  });
}

export async function searchUsersByUsername(q: string): Promise<UserSearchResult[]> {
  const params = new URLSearchParams({ q });
  const data = await requestJson<{ users: UserSearchResult[] }>(`/api/users/search?${params.toString()}`);
  return data.users;
}

export async function fetchFriendsState(): Promise<FriendsState> {
  return requestJson<FriendsState>("/api/friends");
}

export async function fetchNotificationsSummary(): Promise<NotificationsSummary> {
  return requestJson<NotificationsSummary>("/api/notifications");
}

export async function sendFriendRequest(
  username: string
): Promise<FriendsState & { status: string; message: string }> {
  return requestJson<FriendsState & { status: string; message: string }>("/api/friends/request", {
    method: "POST",
    body: JSON.stringify({ username }),
  });
}

export async function acceptFriendRequest(requestId: string): Promise<FriendsState> {
  return requestJson<FriendsState>(`/api/friends/requests/${requestId}/accept`, {
    method: "POST",
  });
}

export async function declineFriendRequest(requestId: string): Promise<FriendsState> {
  return requestJson<FriendsState>(`/api/friends/requests/${requestId}/decline`, {
    method: "POST",
  });
}

export async function cancelFriendRequest(requestId: string): Promise<FriendsState> {
  return requestJson<FriendsState>(`/api/friends/requests/${requestId}`, {
    method: "DELETE",
  });
}

export async function unfriendUser(friendId: string): Promise<FriendsState> {
  return requestJson<FriendsState>(`/api/friends/${friendId}`, {
    method: "DELETE",
  });
}

export async function fetchFriendDetail(friendId: string): Promise<FriendDetailResponse> {
  return requestJson<FriendDetailResponse>(`/api/friends/${friendId}`);
}

export async function fetchChatRooms(): Promise<ChatRoomSummary[]> {
  const data = await requestJson<{ rooms: ChatRoomSummary[] }>("/api/chats");
  return data.rooms;
}

export async function openDirectChat(
  friendId: string
): Promise<{ room: ChatRoomSummary; rooms: ChatRoomSummary[] }> {
  return requestJson<{ room: ChatRoomSummary; rooms: ChatRoomSummary[] }>("/api/chats/direct", {
    method: "POST",
    body: JSON.stringify({ friend_id: friendId }),
  });
}

export async function createGroupChat(
  name: string,
  memberIds: string[]
): Promise<{ room: ChatRoomSummary; rooms: ChatRoomSummary[] }> {
  return requestJson<{ room: ChatRoomSummary; rooms: ChatRoomSummary[] }>("/api/chats/group", {
    method: "POST",
    body: JSON.stringify({ name, member_ids: memberIds }),
  });
}

export async function fetchChatMessages(roomId: string): Promise<ChatMessagesResponse> {
  return requestJson<ChatMessagesResponse>(`/api/chats/${roomId}/messages`);
}

export async function sendChatMessage(
  roomId: string,
  content: string,
  options?: {
    messageType?: "text" | "image" | "voice";
    mediaUrl?: string;
    replyToId?: string;
  }
): Promise<{ message: ChatMessage }> {
  return requestJson<{ message: ChatMessage }>(`/api/chats/${roomId}/messages`, {
    method: "POST",
    body: JSON.stringify({
      content,
      message_type: options?.messageType ?? "text",
      media_url: options?.mediaUrl ?? "",
      reply_to_id: options?.replyToId ?? "",
    }),
  });
}

export async function editChatMessage(
  roomId: string,
  messageId: string,
  content: string
): Promise<{ message: ChatMessage }> {
  return requestJson<{ message: ChatMessage }>(
    `/api/chats/${roomId}/messages/${messageId}`,
    {
      method: "PATCH",
      body: JSON.stringify({ content }),
    }
  );
}

export async function unsendChatMessage(
  roomId: string,
  messageId: string
): Promise<{
  deleted_id: string;
  room: ChatRoomSummary | null;
  messages: ChatMessage[];
  rooms: ChatRoomSummary[];
}> {
  return requestJson(`/api/chats/${roomId}/messages/${messageId}`, {
    method: "DELETE",
  });
}

export async function forwardChatMessage(
  messageId: string,
  payload: { targetRoomIds?: string[]; targetFriendIds?: string[] }
): Promise<{
  forwarded: ChatMessage[];
  forwarded_count: number;
  rooms: ChatRoomSummary[];
}> {
  return requestJson(`/api/chats/messages/${messageId}/forward`, {
    method: "POST",
    body: JSON.stringify({
      target_room_ids: payload.targetRoomIds ?? [],
      target_friend_ids: payload.targetFriendIds ?? [],
    }),
  });
}

export async function clearChatMessages(roomId: string): Promise<{
  cleared_room_id: string;
  deleted_count: number;
  room: ChatRoomSummary | null;
  messages: ChatMessage[];
  rooms: ChatRoomSummary[];
}> {
  return requestJson(`/api/chats/${roomId}/messages`, {
    method: "DELETE",
  });
}

export async function deleteChatRoom(
  roomId: string
): Promise<{ deleted_room_id: string; rooms: ChatRoomSummary[] }> {
  return requestJson(`/api/chats/${roomId}`, {
    method: "DELETE",
  });
}

export async function leaveGroupChat(roomId: string): Promise<{
  left_room_id: string;
  deleted_empty: boolean;
  new_admin_id: string | null;
  rooms: ChatRoomSummary[];
}> {
  return requestJson(`/api/chats/${roomId}/leave`, {
    method: "POST",
  });
}

export async function togglePinChatRoom(
  roomId: string,
  pinned?: boolean
): Promise<{
  room: ChatRoomSummary;
  is_pinned: boolean;
  rooms: ChatRoomSummary[];
}> {
  return requestJson(`/api/chats/${roomId}/pin`, {
    method: "POST",
    body: JSON.stringify(pinned === undefined ? {} : { pinned }),
  });
}

export async function togglePinChatMessage(
  roomId: string,
  messageId: string,
  pinned?: boolean
): Promise<{
  message: ChatMessage;
  room: ChatRoomSummary | null;
  messages: ChatMessage[];
}> {
  return requestJson(`/api/chats/${roomId}/messages/${messageId}/pin`, {
    method: "POST",
    body: JSON.stringify(pinned === undefined ? {} : { pinned }),
  });
}

export async function addGroupMembers(
  roomId: string,
  payload: { user_ids?: string[]; username?: string }
): Promise<{ room: ChatRoomSummary; rooms: ChatRoomSummary[] }> {
  return requestJson<{ room: ChatRoomSummary; rooms: ChatRoomSummary[] }>(
    `/api/chats/${roomId}/members`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export async function removeGroupMember(
  roomId: string,
  memberId: string
): Promise<{ room: ChatRoomSummary; rooms: ChatRoomSummary[] }> {
  return requestJson<{ room: ChatRoomSummary; rooms: ChatRoomSummary[] }>(
    `/api/chats/${roomId}/members/${memberId}`,
    {
      method: "DELETE",
    }
  );
}
