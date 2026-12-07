import { call } from "@decky/api";
import type {
  AuthStatus,
  PluginSettings,
  ThreadState,
  TriggerBinding,
  UpdateStatus,
} from "./types";

export const api = {
  getSettings: () => call<[], PluginSettings>("get_settings"),
  saveSettings: (settings: Partial<PluginSettings>) =>
    call<[Partial<PluginSettings>], PluginSettings>("save_settings", settings),

  setActiveGame: (gameId: string, gameName: string) =>
    call<[string, string], ThreadState>("set_active_game", gameId, gameName),

  getThread: (gameId: string, gameName: string) =>
    call<[string, string], ThreadState>("get_thread", gameId, gameName),

  resetThread: (gameId: string, gameName: string) =>
    call<[string, string], ThreadState>("reset_thread", gameId, gameName),

  captureScreenshot: () =>
    call<[], { ok: boolean; image_b64: string | null; error: string | null }>(
      "capture_screenshot"
    ),

  sendPrompt: (
    gameId: string,
    gameName: string,
    promptText: string,
    includeScreenshot: boolean,
    audioPath: string | null = null
  ) =>
    call<[string, string, string, boolean, string | null], { ok: boolean; error?: string }>(
      "send_prompt",
      gameId,
      gameName,
      promptText,
      includeScreenshot,
      audioPath
    ),

  startPttRecording: () =>
    call<[], { ok: boolean; error?: string }>("start_ptt_recording"),

  stopPttRecording: () =>
    call<[], { ok: boolean; audio_path: string | null; error?: string }>(
      "stop_ptt_recording"
    ),

  startTriggerRecord: (target: "overlay_trigger" | "ptt_trigger") =>
    call<[string], { ok: boolean; binding?: TriggerBinding; error?: string }>(
      "start_trigger_record",
      target
    ),

  getAuthStatus: () => call<[], AuthStatus>("get_auth_status"),
  startCompanionLogin: () =>
    call<[], { ok: boolean; url: string | null; message: string }>(
      "start_companion_login"
    ),
  stopCompanionLogin: () => call<[], { ok: boolean }>("stop_companion_login"),
  startChromeLogin: () =>
    call<[], { ok: boolean; message: string }>("start_chrome_login"),
  importChromeCookies: () =>
    call<[], AuthStatus>("import_chrome_cookies"),
  saveManualCookies: (psid: string, psidts: string) =>
    call<[string, string], AuthStatus>("save_manual_cookies", psid, psidts),

  checkForUpdate: () => call<[], UpdateStatus>("check_for_update"),
  installUpdate: () =>
    call<[], { ok: boolean; message: string }>("install_update"),
};
