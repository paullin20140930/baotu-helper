#Requires AutoHotkey v2.0
; Only the suite wrapper publishes state to the launcher.
if A_Args.Length >= 2 && A_Args[1] = "--managed" && A_Args[2] = "--paused"
    Suspend(true)
SetTimer(PublishState, 150)
OnMessage(0x8001, ToggleFromApp)
OnMessage(0x8002, (*) => ExitApp())
OnMessage(0x8003, (*) => A_IsSuspended ? 2 : 1)
PublishState() {
    global StatusGui
    if IsSet(StatusGui)
        StatusGui.Title := "MHXY-" DllCall("GetCurrentProcessId") "-" HotkeyState()
}
ToggleFromApp(*) {
    ToggleHotkeys()
}
#Include Hotkeys.ahk
