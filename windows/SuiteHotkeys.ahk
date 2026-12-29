#Requires AutoHotkey v2.0
; Only the suite wrapper publishes state to the launcher.
SetTimer(PublishState, 150)
OnMessage(0x8001, ToggleFromApp)
OnMessage(0x8002, (*) => ExitApp())
PublishState() {
    global StatusGui
    if IsSet(StatusGui)
        StatusGui.Title := "MHXY-" DllCall("GetCurrentProcessId") (A_IsSuspended ? "-off" : "-on")
}
ToggleFromApp(*) {
    ToggleHotkeys()
}
#Include Hotkeys.ahk
