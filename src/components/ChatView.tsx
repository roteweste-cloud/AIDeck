import React, { useEffect, useRef, useState } from "react";
import { DialogButton, Focusable, TextField } from "@decky/ui";
import { addEventListener, removeEventListener } from "@decky/api";
import { api } from "../api";
import type {
  ChatMessage,
  PluginSettings,
  StreamChunkPayload,
  ThreadState,
} from "../types";

interface ChatViewProps {
  gameId: string;
  gameName: string;
  initialScreenshotB64: string | null;
  initialThread: ThreadState | null;
  settings: PluginSettings;
  onClose?: () => void;
  compact?: boolean;
}

export const ChatView: React.FC<ChatViewProps> = ({
  gameId,
  gameName,
  initialScreenshotB64,
  initialThread,
  settings,
  onClose,
  compact = false,
}) => {
  const [messages, setMessages] = useState<ChatMessage[]>(
    initialThread?.messages ?? []
  );
  const [turnCount, setTurnCount] = useState<number>(
    initialThread?.turn_count ?? 0
  );
  const maxTurns = initialThread?.max_recommended_turns ?? 15;

  const [screenshotB64, setScreenshotB64] = useState<string | null>(
    initialScreenshotB64
  );
  const [includeScreenshot, setIncludeScreenshot] = useState<boolean>(
    settings.default_include_screenshot
  );
  const [inputText, setInputText] = useState<string>("");
  const [isStreaming, setIsStreaming] = useState<boolean>(false);
  const [streamingText, setStreamingText] = useState<string>("");
  const [isRecording, setIsRecording] = useState<boolean>(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!initialThread) {
      api.getThread(gameId, gameName).then((t) => {
        setMessages(t.messages);
        setTurnCount(t.turn_count);
      });
    }
  }, [gameId, gameName, initialThread]);

  useEffect(() => {
    const onChunk = (payload: StreamChunkPayload) => {
      if (payload.game_id !== gameId) return;
      if (payload.error) {
        setIsStreaming(false);
        setStatusMsg(payload.error);
        setStreamingText("");
        return;
      }
      if (payload.delta) {
        setStreamingText((prev) => prev + payload.delta);
      }
      if (payload.done) {
        setStreamingText((finalText) => {
          if (finalText.trim()) {
            setMessages((prev) => [
              ...prev,
              { role: "assistant", content: finalText },
            ]);
          }
          return "";
        });
        setIsStreaming(false);
        if (typeof payload.turn_count === "number") {
          setTurnCount(payload.turn_count);
        }
      }
    };

    addEventListener("aideck_stream_chunk", onChunk);
    return () => {
      removeEventListener("aideck_stream_chunk", onChunk);
    };
  }, [gameId]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, streamingText]);

  const handleSend = async (promptText: string, audioPath: string | null = null) => {
    const trimmed = promptText.trim();
    if (!trimmed && !audioPath) return;
    if (isStreaming) return;

    setStatusMsg(null);
    setMessages((prev) => [
      ...prev,
      {
        role: "user",
        content: audioPath ? `🎤 ${trimmed || "(Sprachnachricht)"}` : trimmed,
        had_screenshot: includeScreenshot,
        had_audio: Boolean(audioPath),
      },
    ]);
    setInputText("");
    setIsStreaming(true);
    setStreamingText("");

    const res = await api.sendPrompt(
      gameId,
      gameName,
      trimmed,
      includeScreenshot,
      audioPath
    );
    if (!res.ok) {
      setIsStreaming(false);
      setStatusMsg(res.error ?? "Fehler beim Senden an Gemini.");
    }
  };

  const handleReset = async () => {
    const fresh = await api.resetThread(gameId, gameName);
    setMessages(fresh.messages);
    setTurnCount(fresh.turn_count);
    setStreamingText("");
    setStatusMsg("Neuer Chat gestartet.");
  };

  const handleRefreshShot = async () => {
    setStatusMsg("Erfasse Screenshot...");
    const res = await api.captureScreenshot();
    if (res.ok && res.image_b64) {
      setScreenshotB64(res.image_b64);
      setIncludeScreenshot(true);
      setStatusMsg(null);
    } else {
      setStatusMsg(res.error ?? "Screenshot fehlgeschlagen.");
    }
  };

  const togglePtt = async () => {
    if (isRecording) {
      setIsRecording(false);
      const res = await api.stopPttRecording();
      if (res.ok && res.audio_path) {
        await handleSend("", res.audio_path);
      } else {
        setStatusMsg(res.error ?? "Audio-Aufnahme fehlgeschlagen.");
      }
    } else {
      setStatusMsg("🎤 Aufnahme läuft... (erneut drücken zum Senden)");
      const res = await api.startPttRecording();
      if (res.ok) {
        setIsRecording(true);
      } else {
        setStatusMsg(res.error ?? "Mikrofon nicht verfügbar.");
      }
    }
  };

  const turnBadgeColor =
    turnCount >= maxTurns - 3 ? "#f59e0b" : "rgba(255,255,255,0.65)";

  return (
    <Focusable
      style={{
        display: "flex",
        flexDirection: "column",
        gap: "8px",
        height: compact ? "100%" : "72vh",
        maxHeight: compact ? "520px" : "640px",
        color: "#f1f5f9",
        fontSize: "13px",
      }}
    >
      {/* Header */}
      <Focusable
        flow-children="horizontal"
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "8px",
          borderBottom: "1px solid rgba(255,255,255,0.12)",
          paddingBottom: "6px",
        }}
      >
        <div style={{ display: "flex", flexDirection: "column", minWidth: 0 }}>
          <span
            style={{
              fontWeight: 700,
              fontSize: "14px",
              whiteSpace: "nowrap",
              overflow: "hidden",
              textOverflow: "ellipsis",
            }}
          >
            {gameName}
          </span>
          <span style={{ fontSize: "11px", color: turnBadgeColor }}>
            Thread: {turnCount}/{maxTurns} Turns
          </span>
        </div>

        <Focusable
          flow-children="horizontal"
          style={{ display: "flex", gap: "6px", alignItems: "center" }}
        >
          <DialogButton
            style={{ padding: "4px 10px", minWidth: "auto", fontSize: "12px" }}
            onClick={handleReset}
          >
            Neuer Chat
          </DialogButton>
          {onClose && (
            <DialogButton
              style={{ padding: "4px 10px", minWidth: "auto", fontSize: "12px" }}
              onClick={onClose}
            >
              ✕
            </DialogButton>
          )}
        </Focusable>
      </Focusable>

      {/* Screenshot bar */}
      <Focusable
        flow-children="horizontal"
        style={{
          display: "flex",
          alignItems: "center",
          gap: "8px",
          background: "rgba(255,255,255,0.05)",
          padding: "6px 8px",
          borderRadius: "6px",
        }}
      >
        {screenshotB64 && (
          <img
            src={`data:image/jpeg;base64,${screenshotB64}`}
            alt="Screenshot"
            style={{
              width: "64px",
              height: "36px",
              objectFit: "cover",
              borderRadius: "4px",
              opacity: includeScreenshot ? 1 : 0.35,
            }}
          />
        )}
        <DialogButton
          style={{ padding: "4px 10px", minWidth: "auto", fontSize: "12px" }}
          onClick={() => setIncludeScreenshot((v) => !v)}
        >
          {includeScreenshot ? "📸 Mit Screenshot" : "💬 Nur Text"}
        </DialogButton>
        <DialogButton
          style={{ padding: "4px 10px", minWidth: "auto", fontSize: "12px" }}
          onClick={handleRefreshShot}
        >
          Neu aufnehmen
        </DialogButton>
      </Focusable>

      {/* Chat history */}
      <div
        ref={scrollRef}
        style={{
          flex: 1,
          overflowY: "auto",
          display: "flex",
          flexDirection: "column",
          gap: "6px",
          padding: "4px",
        }}
      >
        {messages.length === 0 && !streamingText && (
          <div style={{ opacity: 0.6, fontSize: "12px", padding: "8px 0" }}>
            Stell eine Frage per Sprache (🎤), Quick-Prompt oder Tastatur.
          </div>
        )}
        {messages.map((m, idx) => (
          <div
            key={idx}
            style={{
              alignSelf: m.role === "user" ? "flex-end" : "flex-start",
              background:
                m.role === "user"
                  ? "rgba(59, 130, 246, 0.32)"
                  : "rgba(255, 255, 255, 0.08)",
              padding: "6px 10px",
              borderRadius: "8px",
              maxWidth: "92%",
              whiteSpace: "pre-wrap",
              lineHeight: 1.35,
            }}
          >
            {m.content}
          </div>
        ))}
        {streamingText && (
          <div
            style={{
              alignSelf: "flex-start",
              background: "rgba(16, 185, 129, 0.16)",
              border: "1px solid rgba(16, 185, 129, 0.35)",
              padding: "6px 10px",
              borderRadius: "8px",
              maxWidth: "92%",
              whiteSpace: "pre-wrap",
              lineHeight: 1.35,
            }}
          >
            {streamingText}▍
          </div>
        )}
      </div>

      {statusMsg && (
        <div style={{ fontSize: "11px", color: "#fbbf24" }}>{statusMsg}</div>
      )}

      {/* 1-Click Quick Prompts */}
      <Focusable
        flow-children="horizontal"
        style={{
          display: "flex",
          flexWrap: "wrap",
          gap: "4px",
        }}
      >
        {settings.quick_prompts.map((qp, idx) => (
          <DialogButton
            key={idx}
            disabled={isStreaming}
            style={{
              padding: "4px 8px",
              width: "auto",
              minWidth: "auto",
              flex: "0 1 auto",
              fontSize: "11px",
              background: "rgba(255,255,255,0.08)",
            }}
            onClick={() => handleSend(qp)}
          >
            {qp}
          </DialogButton>
        ))}
      </Focusable>

      {/* Full-width Text Input Row */}
      <div style={{ width: "100%" }}>
        <TextField
          value={inputText}
          placeholder="Frage tippen oder unten 🎤 PTT drücken..."
          onChange={(e) => setInputText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              handleSend(inputText);
            }
          }}
        />
      </div>

      {/* Action Buttons Row: PTT + Send */}
      <Focusable
        flow-children="horizontal"
        style={{ display: "flex", gap: "8px", alignItems: "center" }}
      >
        <DialogButton
          disabled={isStreaming}
          style={{
            padding: "8px 12px",
            flex: 1,
            background: isRecording ? "#dc2626" : undefined,
          }}
          onClick={togglePtt}
        >
          {isRecording ? "⏹ Stopp & Senden" : "🎤 PTT Sprache"}
        </DialogButton>
        <DialogButton
          disabled={isStreaming || !inputText.trim()}
          style={{ padding: "8px 12px", flex: 1 }}
          onClick={() => handleSend(inputText)}
        >
          Senden
        </DialogButton>
      </Focusable>
    </Focusable>
  );
};
