export interface LanguageSpec {
  id: string;
  name: string;
  monaco_id: string;
  filename: string;
  extension: string;
  version_hint: string;
  available: boolean;
  starter_code: string;
}

export interface DataFile {
  name: string;
  content: string;
}

export interface ExecutionResult {
  status: "success" | "compile_error" | "runtime_error" | "timeout" | "unavailable";
  stdout: string;
  stderr: string;
  compile_output: string;
  exit_code: number | null;
  duration_ms: number;
  missing_library?: string | null;
  missing_package?: string | null;
  missing_data_file?: string | null;
  images?: string[];
  html_preview?: string | null;
  auto_installed_packages?: string[];
}

export interface BugReportItem {
  id: string;
  line: number | null;
  severity: "error" | "warning" | "info";
  category?: string;
  kind: string;
  message: string;
  suggestion: string;
  code_snippet?: string | null;
  auto_fixable?: boolean;
}

export interface BugAnalysisMetrics {
  errors: number;
  warnings: number;
  info: number;
  auto_fixable: number;
  by_category: Record<string, number>;
}

export interface BugAnalysisResponse {
  language: string;
  mode?: "deep" | "standard";
  bug_count: number;
  clean: boolean;
  score?: number;
  metrics?: BugAnalysisMetrics;
  summary: string;
  bugs: BugReportItem[];
}

export interface DiffHunkItem {
  type: "hunk" | "add" | "del" | "ctx";
  old_line?: number;
  new_line?: number;
  text: string;
}

export interface AiDebugFixResponse {
  fixed: boolean;
  fixed_code: string;
  explanation: string;
  changes: string[];
  diff_hunks?: DiffHunkItem[];
  changed_lines?: number[];
  passes?: number;
  confidence?: "high" | "medium" | "low";
  verified_clean?: boolean;
  score_before?: number;
  score_after?: number;
  remaining_bugs: BugReportItem[];
  remaining_count: number;
  clean: boolean;
}

export interface LibraryPackage {
  name: string;
  package: string;
  category: string;
  description: string;
  builtin: boolean;
  installed: boolean;
  snippet?: string | null;
}

export interface PackagesResponse {
  language: string;
  supports_install: boolean;
  packages: LibraryPackage[];
  installed?: boolean;
  message?: string;
}

export type ProjectVisibility = "private" | "public";
export type PublicAccessMode = "view" | "edit";

export interface Project {
  id: string;
  title: string;
  language: string;
  code: string;
  stdin: string;
  data_files?: DataFile[];
  last_output: string;
  last_status: string;
  owner_id?: string | null;
  owner_username?: string | null;
  visibility: ProjectVisibility;
  public_access: PublicAccessMode;
  is_owner?: boolean;
  access_mode?: PublicAccessMode | "none";
  created_at: string;
  updated_at: string;
}

export interface UserProfile {
  id: string;
  name: string;
  username: string;
  email: string;
  bio: string;
  preferred_language: string;
  avatar_color: string;
  avatar_image?: string;
  has_passkey?: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProfileState {
  active_profile: UserProfile | null;
  recovery_code?: string;
  session_token?: string;
}

export interface SavedAccountEntry {
  id: string;
  name: string;
  username: string;
  avatar_color: string;
  avatar_image?: string;
  session_token: string;
  last_used_at: string;
}

export interface UserSearchResult extends UserProfile {
  relationship: "none" | "friends" | "requested" | "incoming";
  request_id: string | null;
}

export interface FriendEntry extends UserProfile {
  friendship_id: string;
}

export interface FriendRequestItem {
  request_id: string;
  user: UserProfile;
  created_at: string;
}

export interface FriendsState {
  friends: FriendEntry[];
  requests: FriendRequestItem[];
  requested: FriendRequestItem[];
}

export interface FriendDetailResponse {
  friend: UserProfile;
  projects: Project[];
}

export interface ChatLastMessage {
  id: string;
  content: string;
  message_type?: "text" | "image" | "voice";
  sender_id: string;
  sender_username: string;
  created_at: string;
  status?: "sent" | "seen";
  seen_by?: string[];
  seen_at?: string | null;
}

export interface NotificationsSummary {
  incoming_friend_requests: number;
  unread_messages: number;
  total: number;
  has_notifications: boolean;
}

export interface ChatRoomSummary {
  id: string;
  name: string;
  is_group: boolean;
  created_by: string;
  members: UserProfile[];
  last_message: ChatLastMessage | null;
  unread_count?: number;
  is_pinned?: boolean;
  pinned_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  room_id: string;
  sender_id: string;
  sender_name: string;
  sender_username: string;
  sender_color: string;
  content: string;
  message_type?: "text" | "image" | "voice";
  media_url?: string;
  reply_to_id?: string;
  reply_to_sender?: string;
  reply_to_content?: string;
  reply_to_type?: "text" | "image" | "voice" | "";
  is_edited?: boolean;
  edited_at?: string | null;
  is_forwarded?: boolean;
  is_pinned?: boolean;
  pinned_by?: string | null;
  pinned_by_name?: string | null;
  pinned_at?: string | null;
  created_at: string;
  status?: "sent" | "seen";
  seen_by?: string[];
  seen_at?: string | null;
}

export interface ChatMessagesResponse {
  room: ChatRoomSummary;
  messages: ChatMessage[];
}

export interface ForgotPasswordResponse {
  sent: boolean;
  email: string;
  username: string;
  delivery: "smtp" | "local_preview";
  message: string;
  preview_password?: string | null;
}

export interface CloudWorkspaceState {
  user_id: string;
  last_view: string;
  active_project_id: string | null;
  draft_title: string;
  draft_language: string;
  draft_code: string;
  draft_stdin: string;
  draft_output: string;
  draft_status: string;
  theme: ThemeMode;
  updated_at: string;
}

export interface AdminUserSummary extends UserProfile {
  passkey?: string;
  project_count: number;
  friend_count: number;
  chat_count: number;
}

export interface AdminUserProfile extends UserProfile {
  passkey?: string;
}

export interface AdminOverviewResponse {
  stats: {
    total_users: number;
    total_projects: number;
    total_chat_rooms: number;
    total_messages: number;
  };
  users: AdminUserSummary[];
  guest_projects: Project[];
}

export interface AdminUserDetailResponse {
  profile: AdminUserProfile;
  projects: Project[];
  workspace: CloudWorkspaceState | null;
  friends_state: FriendsState;
  chats: ChatRoomSummary[];
}

export type ThemeMode = "dark" | "light";

export type AppView =
  | "welcome"
  | "auth-choice"
  | "landing"
  | "forgot-password"
  | "admin-portal"
  | "setup-language"
  | "setup-name"
  | "editor"
  | "projects"
  | "dashboard"
  | "friend-detail";
