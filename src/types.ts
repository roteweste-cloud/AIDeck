export interface ChatMessage {
  id?: number;
  role: "user" | "assistant";
  content: string;
  had_screenshot?: boolean;
  had_audio?: boolean;
  created_at?: number;
}

export interface ThreadState {
  game_id: string;
  game_name: string;
  turn_count: number;
  max_recommended_turns: number;
  messages: ChatMessage[];
}

export interface TriggerBinding {
  type: "keyboard" | "gamepad" | "hidraw";
  keys: string[];
  label: string;
}

export interface PluginSettings {
  overlay_trigger: TriggerBinding;
  ptt_trigger: TriggerBinding;
  overlay_mode: "floating" | "qam_fallback";
  default_include_screenshot: boolean;
  quick_prompts: string[];
  gemini_model: string;
}

export interface AuthStatus {
  authenticated: boolean;
  provider: string;
  message: string;
  chrome_login_running?: boolean;
}

export interface UpdateStatus {
  current_version: string;
  latest_version: string | null;
  update_available: boolean;
  download_url?: string;
  release_notes?: string;
  error?: string;
}

export interface OpenOverlayPayload {
  game_id: string;
  game_name: string;
  screenshot_b64: string | null;
  screenshot_error: string | null;
  thread: ThreadState;
}

export interface StreamChunkPayload {
  game_id: string;
  delta: string;
  done: boolean;
  error?: string;
  turn_count?: number;
}
