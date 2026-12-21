param(
  [string]$Action = "list",   # list | focus | click | dclick | rclick | key | text | rect
  [string]$Title = "",
  [int]$X = 0, [int]$Y = 0,
  [string]$Keys = "",
  [string]$Text = ""
)
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
public static class Win32 {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lParam);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder sb, int max);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint dx, uint dy, uint data, UIntPtr extra);
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
  [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr hWnd, out RECT rect);
  [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr hWnd, ref POINT pt);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern uint MapVirtualKey(uint code, uint mapType);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
  [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint idAttach, uint idAttachTo, bool fAttach);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern void SwitchToThisWindow(IntPtr hWnd, bool fAltTab);
  public static void ForceForeground(IntPtr h) {
    uint pid; uint fgThread = GetWindowThreadProcessId(GetForegroundWindow(), out pid);
    uint curThread = GetCurrentThreadId();
    AttachThreadInput(curThread, fgThread, true);
    ShowWindow(h, 9);
    BringWindowToTop(h);
    SetForegroundWindow(h);
    SwitchToThisWindow(h, true);
    AttachThreadInput(curThread, fgThread, false);
  }
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }
  public static List<string> List() {
    var res = new List<string>();
    EnumWindows((h, l) => {
      if (!IsWindowVisible(h)) return true;
      var sb = new StringBuilder(512);
      GetWindowText(h, sb, 512);
      var t = sb.ToString();
      if (t.Length > 0) {
        RECT r; GetWindowRect(h, out r);
        res.Add(h.ToInt64() + "|" + t + "|" + r.Left + "," + r.Top + "," + r.Right + "," + r.Bottom);
      }
      return true;
    }, IntPtr.Zero);
    return res;
  }
  public static IntPtr Find(string sub) {
    IntPtr found = IntPtr.Zero;
    EnumWindows((h, l) => {
      if (!IsWindowVisible(h)) return true;
      var sb = new StringBuilder(512);
      GetWindowText(h, sb, 512);
      if (sb.ToString().IndexOf(sub, StringComparison.OrdinalIgnoreCase) >= 0) { found = h; return false; }
      return true;
    }, IntPtr.Zero);
    return found;
  }
  public static void Click(int x, int y) {
    SetCursorPos(x, y); System.Threading.Thread.Sleep(120);
    mouse_event(0x0002, 0, 0, 0, UIntPtr.Zero); System.Threading.Thread.Sleep(60);
    mouse_event(0x0004, 0, 0, 0, UIntPtr.Zero);
  }
}
"@
function Get-Hwnd([string]$t) { return [Win32]::Find($t) }
[Win32]::SetProcessDPIAware() | Out-Null

switch ($Action) {
  "list" {
    [Win32]::List() | ForEach-Object { Write-Output $_ }
  }
  "fg" {
    $fh = [Win32]::GetForegroundWindow()
    $sb = New-Object System.Text.StringBuilder 512
    [Win32]::GetWindowText($fh, $sb, 512) | Out-Null
    Write-Output "$fh|$($sb.ToString())"
  }
  "focus" {
    $h = Get-Hwnd $Title
    if ($h -eq [IntPtr]::Zero) { Write-Output "not found"; break }
    [Win32]::ShowWindow($h, 9) | Out-Null
    [Win32]::SetForegroundWindow($h) | Out-Null
    Start-Sleep -Milliseconds 500
    Write-Output "focused $h"
  }
  "force" {
    $h = Get-Hwnd $Title
    if ($h -eq [IntPtr]::Zero) { Write-Output "not found"; break }
    [Win32]::ForceForeground($h)
    Start-Sleep -Milliseconds 500
    Write-Output "forced $h"
  }
  "fclick" {
    $h = Get-Hwnd $Title
    if ($h -eq [IntPtr]::Zero) { Write-Output "not found"; break }
    [Win32]::ForceForeground($h)
    Start-Sleep -Milliseconds 400
    [Win32]::Click($X, $Y)
    Write-Output "forced+clicked $h @ $X,$Y"
  }
  "fkey" {
    $h = Get-Hwnd $Title
    if ($h -eq [IntPtr]::Zero) { Write-Output "not found"; break }
    [Win32]::ForceForeground($h)
    Start-Sleep -Milliseconds 400
    foreach ($k in $Keys.Split(',')) {
      $vk = [byte][Convert]::ToInt32($k.Trim(), 16)
      $sc = [byte]([Win32]::MapVirtualKey([uint32]$vk, 0) -band 0xFF)
      [Win32]::keybd_event($vk, $sc, 0, [UIntPtr]::Zero)
      Start-Sleep -Milliseconds 70
      [Win32]::keybd_event($vk, $sc, 2, [UIntPtr]::Zero)
      Start-Sleep -Milliseconds 130
    }
    Write-Output "forced+keys $h $Keys"
  }
  "minimize" {
    $h = Get-Hwnd $Title
    if ($h -eq [IntPtr]::Zero) { Write-Output "not found"; break }
    [Win32]::ShowWindow($h, 6) | Out-Null
    Write-Output "minimized $h"
  }
  "rect" {
    $h = Get-Hwnd $Title
    if ($h -eq [IntPtr]::Zero) { Write-Output "not found"; break }
    $r = New-Object Win32+RECT
    [Win32]::GetWindowRect($h, [ref]$r) | Out-Null
    Write-Output "$($r.Left),$($r.Top),$($r.Right),$($r.Bottom)"
  }
  "click" { [Win32]::Click($X, $Y); Write-Output "clicked $X,$Y" }
  "dclick" {
    [Win32]::SetCursorPos($X, $Y); Start-Sleep -Milliseconds 120
    [Win32]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); [Win32]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero)
    Start-Sleep -Milliseconds 80
    [Win32]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); [Win32]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero)
    Write-Output "dclicked $X,$Y"
  }
  "rclick" {
    [Win32]::SetCursorPos($X, $Y); Start-Sleep -Milliseconds 120
    [Win32]::mouse_event(0x0008,0,0,0,[UIntPtr]::Zero); [Win32]::mouse_event(0x0010,0,0,0,[UIntPtr]::Zero)
    Write-Output "rclicked $X,$Y"
  }
  "key" {
    # Keys: comma separated VK numbers, e.g. 0x0D for Enter, 0x1B Esc, 0x20 Space
    foreach ($k in $Keys.Split(',')) {
      $vk = [byte][Convert]::ToInt32($k.Trim(), 16)
      $sc = [byte]([Win32]::MapVirtualKey([uint32]$vk, 0) -band 0xFF)
      [Win32]::keybd_event($vk, $sc, 0, [UIntPtr]::Zero)
      Start-Sleep -Milliseconds 70
      [Win32]::keybd_event($vk, $sc, 2, [UIntPtr]::Zero)
      Start-Sleep -Milliseconds 130
    }
    Write-Output "sent keys $Keys"
  }
  "text" {
    [System.Windows.Forms.SendKeys]::SendWait($Text)
    Write-Output "sent text"
  }
}