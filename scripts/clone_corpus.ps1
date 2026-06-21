# 从国内 Gitee 镜像 clone hello-agents（GitHub 网络不通时用）
$ErrorActionPreference = "Stop"
$dest = "E:\projects\hello-agents"

if (Test-Path "$dest\.git") {
    Write-Host "已存在 $dest，跳过 clone。若要更新：cd $dest && git pull" -ForegroundColor Yellow
    exit 0
}

New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
Write-Host "正在从 Gitee 镜像 clone..." -ForegroundColor Cyan
git clone --depth 1 https://gitee.com/yinlingchaoliu/hello-agents.git $dest
Write-Host "完成: $dest" -ForegroundColor Green
