import React from "react";
import { ModalRoot } from "@decky/ui";
import { ChatView } from "./ChatView";
import type { OpenOverlayPayload, PluginSettings } from "../types";

interface FloatingOverlayProps {
  payload: OpenOverlayPayload;
  settings: PluginSettings;
  closeModal?: () => void;
}

export const FloatingOverlay: React.FC<FloatingOverlayProps> = ({
  payload,
  settings,
  closeModal,
}) => {
  return (
    <ModalRoot
      onCancel={closeModal}
      closeModal={closeModal}
      bAllowFullSize={false}
    >
      <div
        style={{
          width: "520px",
          maxWidth: "90vw",
          background: "rgba(15, 23, 42, 0.94)",
          borderRadius: "10px",
          padding: "12px",
          border: "1px solid rgba(148, 163, 184, 0.25)",
        }}
      >
        <ChatView
          gameId={payload.game_id}
          gameName={payload.game_name}
          initialScreenshotB64={payload.screenshot_b64}
          initialThread={payload.thread}
          settings={settings}
          onClose={closeModal}
        />
      </div>
    </ModalRoot>
  );
};
