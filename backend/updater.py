"""GitHub Releases auto-update checker and SHA-256 verified 1-click self-updater."""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict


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
        try:
            import httpx

            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                r = await client.get(
                    LATEST_RELEASE_API,
                    headers={"Accept": "application/vnd.github+json"},
                )
                if r.status_code != 200:
                    return {
                        "current_version": cur,
                        "latest_version": None,
                        "update_available": False,
                        "error": f"GitHub API HTTP {r.status_code}",
                    }
                data = r.json()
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
        except Exception as exc:
            return {
                "current_version": cur,
                "latest_version": None,
                "update_available": False,
                "error": str(exc),
            }

    async def install_latest(self) -> Dict[str, Any]:
        info = await self.check_for_update()
        zip_url = info.get("download_url")
        if not info.get("update_available") or not zip_url:
            return {"ok": False, "message": "Kein neueres Release gefunden."}

        try:
            import httpx

            with tempfile.TemporaryDirectory(prefix="aideck_upd_") as tmp:
                tmp_path = Path(tmp)
                zip_file = tmp_path / "AIDeck.zip"
                sha_url = zip_url.rsplit("/", 1)[0] + "/SHA256SUMS"

                async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
                    r_zip = await client.get(zip_url)
                    r_zip.raise_for_status()
                    zip_file.write_bytes(r_zip.content)

                    # Optional SHA256 verification if SHA256SUMS asset exists
                    r_sha = await client.get(sha_url)
                    if r_sha.status_code == 200:
                        expected = ""
                        for line in r_sha.text.splitlines():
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

            return {
                "ok": True,
                "message": f"Update auf v{info['latest_version']} installiert! Bitte Decky-Plugin kurz neu laden.",
            }
        except Exception as exc:
            return {"ok": False, "message": f"Update fehlgeschlagen: {exc}"}
