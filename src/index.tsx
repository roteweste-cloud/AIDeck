import React, { useEffect, useState } from "react";
import {
  addEventListener,
  definePlugin,
  removeEventListener,
  toaster,
} from "@decky/api";
import { Router, showModal } from "@decky/ui";
import { api } from "./api";
import { FloatingOverlay } from "./components/FloatingOverlay";
import { QAMPanel } from "./components/QAMPanel";
import type { OpenOverlayPayload } from "./types";

function getRunningGame(): { gameId: string; gameName: string } {
  const app = Router.MainRunningApp;
  if (app && app.appid) {
    return {
      gameId: String(app.appid),
      gameName: app.display_name || `App ${app.appid}`,
    };
  }
  return { gameId: "steam_home", gameName: "SteamOS / Allgemein" };
}

export default definePlugin(() => {
  let activeModalClose: (() => void) | null = null;

  const openFloatingOverlay = async (payload?: OpenOverlayPayload) => {
    const settings = await api.getSettings();
    const { gameId, gameName } = getRunningGame();

    if (activeModalClose) {
      activeModalClose();
      activeModalClose = null;
      return;
    }

    let resolvedPayload = payload;
    if (!resolvedPayload) {
      const [shot, thread] = await Promise.all([
        api.captureScreenshot(),
        api.getThread(gameId, gameName),
      ]);
      resolvedPayload = {
        game_id: gameId,
        game_name: gameName,
        screenshot_b64: shot.image_b64,
        screenshot_error: shot.error,
        thread,
      };
    }

    const modalResult = showModal(
      <FloatingOverlay
        payload={resolvedPayload}
        settings={settings}
        closeModal={() => {
          activeModalClose = null;
        }}
      />
    );
    activeModalClose = () => {
      modalResult.Close();
      activeModalClose = null;
    };
  };

  const onBackendTriggerOverlay = (payload: OpenOverlayPayload) => {
    const { gameId, gameName } = getRunningGame();
    openFloatingOverlay({
      ...payload,
      game_id: payload.game_id || gameId,
      game_name: payload.game_name || gameName,
    });
  };

  const onBackendToast = (title: string, body: string) => {
    toaster.toast({ title, body });
  };

  addEventListener("aideck_open_overlay", onBackendTriggerOverlay);
  addEventListener("aideck_toast", onBackendToast);

  // Sync active game periodically on app change
  const syncInterval = window.setInterval(() => {
    const { gameId, gameName } = getRunningGame();
    api.setActiveGame(gameId, gameName).catch(() => {});
  }, 5000);

  const QAMWrapper: React.FC = () => {
    const [game, setGame] = useState(getRunningGame);
    useEffect(() => {
      setGame(getRunningGame());
    }, []);
    return (
      <QAMPanel
        currentGameId={game.gameId}
        currentGameName={game.gameName}
        onOpenOverlayNow={() => openFloatingOverlay()}
      />
    );
  };

  return {
    name: "AIDeck",
    titleView: <div>AIDeck</div>,
    content: <QAMWrapper />,
    icon: <span>✨</span>,
    onDismount() {
      window.clearInterval(syncInterval);
      removeEventListener("aideck_open_overlay", onBackendTriggerOverlay);
      removeEventListener("aideck_toast", onBackendToast);
      if (activeModalClose) {
        activeModalClose();
      }
    },
  };
});
