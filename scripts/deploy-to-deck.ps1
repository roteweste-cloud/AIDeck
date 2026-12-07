param(
    [string]$DeckHost = "steamdeck",
    [string]$DeckUser = "deck"
)

$ErrorActionPreference = "Stop"

Write-Host "Building frontend..." -ForegroundColor Cyan
npx --yes pnpm@10.32.1 run build

$RemotePluginDir = "/home/$DeckUser/homebrew/plugins/AIDeck"
Write-Host "Deploying to $DeckUser@${DeckHost}:$RemotePluginDir ..." -ForegroundColor Cyan

ssh "$DeckUser@$DeckHost" "sudo mkdir -p $RemotePluginDir && sudo chown -R ${DeckUser}:${DeckUser} $RemotePluginDir"
scp -r plugin.json package.json main.py dist backend "$DeckUser@${DeckHost}:$RemotePluginDir/"

Write-Host "Restarting Decky Loader..." -ForegroundColor Cyan
ssh "$DeckUser@$DeckHost" "sudo systemctl restart plugin_loader.service"
Write-Host "Done! AIDeck deployed and reloaded." -ForegroundColor Green
