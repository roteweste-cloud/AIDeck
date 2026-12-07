import React, { useEffect, useState } from "react";
import {
  ButtonItem,
  PanelSection,
  PanelSectionRow,
  ToggleField,
} from "@decky/ui";
import { toaster } from "@decky/api";
import { api } from "../api";
import { ChatView } from "./ChatView";
import type { AuthStatus, PluginSettings, UpdateStatus } from "../types";

interface QAMPanelProps {
  currentGameId: string;
  currentGameName: string;
  onOpenOverlayNow: () => void;
}

export const QAMPanel: React.FC<QAMPanelProps> = ({
  currentGameId,
  currentGameName,
  onOpenOverlayNow,
}) => {
  const [settings, setSettings] = useState<PluginSettings | null>(null);
  const [auth, setAuth] = useState<AuthStatus | null>(null);
  const [update, setUpdate] = useState<UpdateStatus | null>(null);
  const [recordingTarget, setRecordingTarget] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [updateMsg, setUpdateMsg] = useState<string | null>(null);
  const [isUpdating, setIsUpdating] = useState<boolean>(false);
  const [companionUrl, setCompanionUrl] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [showInlineChat, setShowInlineChat] = useState<boolean>(false);

  const notify = (msg: string) => {
    setFeedback(msg);
    toaster.toast({ title: "AIDeck", body: msg });
  };

  const loadAll = async () => {
    setLoadError(null);
    try {
      const s = await api.getSettings();
      setSettings(s);
    } catch (err) {
      setLoadError(`Backend nicht erreichbar: ${String(err)}`);
      return;
    }

    api
      .getAuthStatus()
      .then(setAuth)
      .catch((err) => setFeedback(`Auth-Status Fehler: ${String(err)}`));

    api
      .checkForUpdate()
      .then(setUpdate)
      .catch(() => {});
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleRecordTrigger = async (
    target: "overlay_trigger" | "ptt_trigger"
  ) => {
    setRecordingTarget(target);
    setFeedback("Drücke jetzt deine gewünschte Taste / Kombo (5s Timeout)...");
    const res = await api.startTriggerRecord(target);
    setRecordingTarget(null);
    if (res.ok && res.binding) {
      setFeedback(`Trigger gespeichert: ${res.binding.label}`);
      const updated = await api.getSettings();
      setSettings(updated);
    } else {
      setFeedback(res.error ?? "Aufnahme abgebrochen.");
    }
  };

  const handleStartCompanionLogin = async () => {
    const res = await api.startCompanionLogin();
    if (res.ok && res.url) {
      setCompanionUrl(res.url);
    }
    notify(res.message);
  };

  const handleStartChromeLogin = async () => {
    const res = await api.startChromeLogin();
    notify(res.message);
  };

  const handleImportCookies = async () => {
    const res = await api.importChromeCookies();
    setAuth(res);
    notify(res.message);
  };

  const handleCheckUpdate = async () => {
    setIsUpdating(true);
    setUpdateMsg("Prüfe GitHub Releases...");
    try {
      const res = await api.checkForUpdate();
      setUpdate(res);
      if (res.error) {
        setUpdateMsg(`Fehler: ${res.error}`);
      } else if (res.update_available) {
        setUpdateMsg(`Neue Version v${res.latest_version} verfügbar!`);
        toaster.toast({ title: "AIDeck Update", body: `v${res.latest_version} verfügbar!` });
      } else {
        setUpdateMsg(`Bereits aktuell (v${res.current_version}).`);
      }
    } catch (err) {
      setUpdateMsg(`Prüfung fehlgeschlagen: ${String(err)}`);
    } finally {
      setIsUpdating(false);
    }
  };

  const handleInstallUpdate = async () => {
    setIsUpdating(true);
    setUpdateMsg("Lade AIDeck.zip herunter & installiere...");
    toaster.toast({ title: "AIDeck", body: "Update wird geladen..." });
    try {
      const res = await api.installUpdate();
      setUpdateMsg(res.message);
      toaster.toast({ title: "AIDeck", body: res.message });
    } catch (err) {
      setUpdateMsg(`Update-Fehler: ${String(err)}`);
    } finally {
      setIsUpdating(false);
    }
  };

  if (!settings) {
    return (
      <PanelSection title="AIDeck">
        <PanelSectionRow>
          <div style={{ fontSize: "12px", color: loadError ? "#f87171" : undefined }}>
            {loadError ?? "Lade Einstellungen..."}
          </div>
        </PanelSectionRow>
        {loadError && (
          <PanelSectionRow>
            <ButtonItem layout="below" onClick={loadAll}>
              Erneut versuchen
            </ButtonItem>
          </PanelSectionRow>
        )}
      </PanelSection>
    );
  }

  return (
    <>
      <PanelSection title="AIDeck Schnellstart">
        <PanelSectionRow>
          <div style={{ fontSize: "12px", opacity: 0.8 }}>
            Aktuelles Spiel: <strong>{currentGameName}</strong>
          </div>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={onOpenOverlayNow}>
            Floating-Overlay jetzt öffnen
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label="Inline-Chat im QAM (Fallback)"
            checked={showInlineChat || settings.overlay_mode === "qam_fallback"}
            onChange={(val) => {
              setShowInlineChat(val);
              api
                .saveSettings({
                  overlay_mode: val ? "qam_fallback" : "floating",
                })
                .then(setSettings);
            }}
          />
        </PanelSectionRow>
      </PanelSection>

      {(showInlineChat || settings.overlay_mode === "qam_fallback") && (
        <PanelSection title="Chat (QAM-Fallback)">
          <PanelSectionRow>
            <ChatView
              gameId={currentGameId}
              gameName={currentGameName}
              initialScreenshotB64={null}
              initialThread={null}
              settings={settings}
              compact
            />
          </PanelSectionRow>
        </PanelSection>
      )}

      <PanelSection title="Gemini Web-Login (ohne API-Key)">
        <PanelSectionRow>
          <div style={{ fontSize: "12px" }}>
            Status:{" "}
            <strong
              style={{ color: auth?.authenticated ? "#4ade80" : "#f87171" }}
            >
              {auth?.authenticated ? "Verbunden" : "Nicht angemeldet"}
            </strong>
            {auth?.message ? ` — ${auth.message}` : ""}
          </div>
        </PanelSectionRow>
        {feedback && (
          <PanelSectionRow>
            <div style={{ fontSize: "12px", color: "#fbbf24" }}>{feedback}</div>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={handleStartCompanionLogin}>
            Login-Seite für PC/Handy starten (Game Mode)
          </ButtonItem>
        </PanelSectionRow>
        {companionUrl && (
          <PanelSectionRow>
            <div
              style={{
                fontSize: "12px",
                background: "rgba(59,130,246,0.18)",
                padding: "8px",
                borderRadius: "6px",
                wordBreak: "break-all",
              }}
            >
              Öffne im Browser auf PC/Handy:
              <br />
              <strong style={{ color: "#93c5fd" }}>{companionUrl}</strong>
            </div>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={handleStartChromeLogin}>
            Alternativ: Chrome-Login (nur Desktop-Modus)
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={handleImportCookies}>
            Session aus Chrome übernehmen (CDP)
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            onClick={() => api.getAuthStatus().then(setAuth)}
          >
            Login-Status neu prüfen
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title="Frei belegbare Trigger">
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={recordingTarget !== null}
            onClick={() => handleRecordTrigger("overlay_trigger")}
          >
            Overlay-Trigger: {settings.overlay_trigger.label}
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={recordingTarget !== null}
            onClick={() => handleRecordTrigger("ptt_trigger")}
          >
            Push-to-Talk: {settings.ptt_trigger.label}
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label="Standardmäßig Screenshot mitsenden"
            checked={settings.default_include_screenshot}
            onChange={(val) => {
              api
                .saveSettings({ default_include_screenshot: val })
                .then(setSettings);
            }}
          />
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title="Updates (GitHub Releases)">
        <PanelSectionRow>
          <div style={{ fontSize: "12px" }}>
            Installiert: v{update?.current_version ?? "3.0.4"}
            {update?.latest_version ? ` | Neu: v${update.latest_version}` : ""}
          </div>
        </PanelSectionRow>
        {(updateMsg || update?.error) && (
          <PanelSectionRow>
            <div style={{ fontSize: "12px", color: "#fbbf24" }}>
              {updateMsg ?? update?.error}
            </div>
          </PanelSectionRow>
        )}
        {update?.update_available && (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={isUpdating}
              onClick={handleInstallUpdate}
            >
              Jetzt auf v{update.latest_version} aktualisieren
            </ButtonItem>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={isUpdating}
            onClick={handleCheckUpdate}
          >
            Auf Updates prüfen
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>

      {feedback && (
        <PanelSection>
          <PanelSectionRow>
            <div style={{ fontSize: "12px", color: "#fbbf24" }}>{feedback}</div>
          </PanelSectionRow>
        </PanelSection>
      )}
    </>
  );
};
