param(
  [Parameter(Mandatory=$true)][string]$Hwnd,
  [string]$Keys = "",      # comma separated hex VK list (posts KEYDOWN/KEYUP)
  [string]$Text = "",      # literal text to post as WM_CHAR sequence
  [string]$VkScan = ""     # optional custom "vk:scan" pairs comma separated
)
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class PM {
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern bool PostMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);
  [DllImport("user32.dll")] public static extern uint MapVirtualKey(uint code, uint mapType);
}
"@
$h = [IntPtr][int64]$Hwnd
if ($Keys) {
  foreach ($k in $Keys.Split(',')) {
    $vk = [int][Convert]::ToInt32($k.Trim(), 16)
    $sc = [int]([PM]::MapVirtualKey([uint32]$vk, 0) -band 0xFF)
    $down = [IntPtr](1 -bor ($sc -shl 16))                    # repeat=1, scancode
    $lup  = [int64]1
    $lup  = $lup -bor ($sc -shl 16) -bor (1 -shl 30) -bor ([int64]1 -shl 31)
    [PM]::PostMessage($h, 0x0100, [IntPtr]$vk, $down) | Out-Null   # WM_KEYDOWN
    Start-Sleep -Milliseconds 50
    [PM]::PostMessage($h, 0x0101, [IntPtr]$vk, [IntPtr]$lup) | Out-Null  # WM_KEYUP
    Start-Sleep -Milliseconds 60
    Write-Output "posted key vk=$vk sc=$sc"
  }
}
if ($Text) {
  foreach ($ch in $Text.ToCharArray()) {
    [PM]::PostMessage($h, 0x0102, [IntPtr][int]$ch, [IntPtr]1) | Out-Null  # WM_CHAR repeat=1
    Start-Sleep -Milliseconds 25
  }
  Write-Output "posted text chars=$($Text.Length)"
}