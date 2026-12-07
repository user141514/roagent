param([string]$ImagePath = "", [int]$Width = 900)
$ErrorActionPreference="Stop"
$p=if($ImagePath){$ImagePath}else{Join-Path $env:LOCALAPPDATA "Temp\roagent-codex-qa\roagent-codex-bot-desktop.png"}
Add-Type -AssemblyName System.Drawing
$im=[System.Drawing.Image]::FromFile($p)
$height=[Math]::Max(1,[int]($im.Height*$Width/$im.Width))
$b=[System.Drawing.Bitmap]::new($im,$Width,$height)
$m=[System.IO.MemoryStream]::new()
$c=[System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object { $_.MimeType -eq "image/jpeg" } | Select-Object -First 1
$pr=[System.Drawing.Imaging.EncoderParameters]::new(1)
$pr.Param[0]=[System.Drawing.Imaging.EncoderParameter]::new([System.Drawing.Imaging.Encoder]::Quality,[long]46)
$b.Save($m,$c,$pr)
[Console]::Write([Convert]::ToBase64String($m.ToArray()))
$pr.Dispose();$m.Dispose();$b.Dispose();$im.Dispose()
