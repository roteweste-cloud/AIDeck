"""GitHub Releases auto-update checker and SHA-256 verified 1-click self-updater using native SteamOS curl."""
from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, Tuple


REPO_SLUG = "roteweste-cloud/AIDeck"
LATEST_RELEASE_API = f"https://api.github.com/repos/{REPO_SLUG}/releases/latest"


def _parse_version(v: str) -> tuple[int, ...]:
    cleaned = v.strip().lstrip("vV")
    parts = []
    for p in cleaned.split("."):
        try:
            parts.append(int(p))
        except ValueError:
            parts.append(0)
    return tuple(parts)


async def _curl_get(url: str, output_file: Path | None = None, timeout: float = 15.0) -> Tuple[int, bytes, str]:
    """Use SteamOS native curl so system CA certificates always work (avoids Decky Python SSL errors)."""
    cmd = ["curl", "-fsSL", "--max-time", str(int(timeout)), "-H", "Accept: application/vnd.github+json"]
    if output_file is not None:
        cmd.extend(["-o", str(output_file)])
    cmd.append(url)
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout + 5.0)
        return proc.returncode or 0, stdout, stderr.decode(errors="ignore").strip()
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return -1, b"", "Zeitüberschreitung bei curl"


class PluginUpdater:
    def __init__(self, plugin_dir: str):
        self.plugin_dir = Path(plugin_dir)

    def current_version(self) -> str:
        pj = self.plugin_dir / "plugin.json"
        if pj.exists():
            try:
                return json.loads(pj.read_text(encoding="utf-8")).get("version", "0.0.0")
            except Exception:
                pass
        return "0.0.0"

    async def check_for_update(self) -> Dict[str, Any]:
        cur = self.current_version()
        rc, stdout, err = await _curl_get(LATEST_RELEASE_API, timeout=10.0)
        if rc != 0:
            return {
                "current_version": cur,
                "latest_version": None,
                "update_available": False,
                "error": f"GitHub-Abruf fehlgeschlagen (rc={rc}): {err or 'keine Verbindung'}",
            }

        try:
            data = json.loads(stdout.decode("utf-8"))
        except Exception as exc:
            return {
                "current_version": cur,
                "latest_version": None,
                "update_available": False,
                "error": f"Ungültige GitHub-Antwort: {exc}",
            }

        tag = data.get("tag_name", "")
        latest = tag.lstrip("vV")
        zip_url = None
        for asset in data.get("assets", []):
            if asset.get("name") == "AIDeck.zip":
                zip_url = asset.get("browser_download_url")
                break
        return {
            "current_version": cur,
            "latest_version": latest or None,
            "update_available": bool(
                latest and zip_url and _parse_version(latest) > _parse_version(cur)
            ),
            "download_url": zip_url,
            "release_notes": (data.get("body") or "")[:400],
        }

    async def install_latest(self) -> Dict[str, Any]:
        info = await self.check_for_update()
        if info.get("error"):
            return {"ok": False, "message": info["error"]}
        zip_url = info.get("download_url")
        if not info.get("update_available") or not zip_url:
            return {
                "ok": False,
                "message": f"Bereits aktuell (v{info['current_version']}).",
            }

        try:
            with tempfile.TemporaryDirectory(prefix="aideck_upd_") as tmp:
                tmp_path = Path(tmp)
                zip_file = tmp_path / "AIDeck.zip"
                sha_file = tmp_path / "SHA256SUMS"
                sha_url = zip_url.rsplit("/", 1)[0] + "/SHA256SUMS"

                rc_zip, _, err_zip = await _curl_get(zip_url, output_file=zip_file, timeout=60.0)
                if rc_zip != 0 or not zip_file.exists():
                    return {
                        "ok": False,
                        "message": f"Download fehlgeschlagen: {err_zip or rc_zip}",
                    }

                rc_sha, _, _ = await _curl_get(sha_url, output_file=sha_file, timeout=15.0)
                if rc_sha == 0 and sha_file.exists():
                    expected = ""
                    for line in sha_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                        if "AIDeck.zip" in line:
                            expected = line.split()[0].strip().lower()
                            break
                    if expected:
                        actual = hashlib.sha256(zip_file.read_bytes()).hexdigest().lower()
                        if actual != expected:
                            return {
                                "ok": False,
                                "message": "SHA-256-Prüfsumme stimmt nicht überein! Update abgebrochen.",
                            }

                extract_dir = tmp_path / "extracted"
                with zipfile.ZipFile(zip_file, "r") as zf:
                    zf.extractall(extract_dir)

                new_root = extract_dir / "AIDeck"
                if not (new_root / "plugin.json").exists():
                    return {
                        "ok": False,
                        "message": "Ungültiges Release-ZIP (AIDeck/plugin.json fehlt).",
                    }

                backup_dir = self.plugin_dir.parent / "AIDeck.bak"
                if backup_dir.exists():
                    shutil.rmtree(backup_dir, ignore_errors=True)

                shutil.move(str(self.plugin_dir), str(backup_dir))
                try:
                    shutil.copytree(str(new_root), str(self.plugin_dir))
                except Exception:
                    shutil.move(str(backup_dir), str(self.plugin_dir))
                    raise
                shutil.rmtree(backup_dir, ignore_errors=True)

            # Schedule a detached Decky Loader reload so the new version activates automatically
            await asyncio.create_subprocess_exec(
                "sh",
                "-c",
                "sleep 1.5 && systemctl restart plugin_loader.service",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                start_new_session=True,
            )
            return {
                "ok": True,
                "message": f"Update auf v{info['latest_version']} installiert! Decky startet kurz neu...",
            }
        except Exception as exc:
            return {"ok": False, "message": f"Update fehlgeschlagen: {exc}"}
