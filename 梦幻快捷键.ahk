#Requires AutoHotkey v2.0
#SingleInstance Force

CoordMode("Mouse", "Client")

RunningMode := ""
SoloWindow := 0
SoloStep := 0
CancelRequested := false
TypingUntil := 0
TypingWindow := 0

; 常驻状态栏：不激活窗口，分层窗口配合 WS_EX_TRANSPARENT 让鼠标穿透。
StatusGui := Gui("+AlwaysOnTop -Caption +ToolWindow +E0x08000020", "梦幻快捷键状态")
StatusGui.BackColor := "16232F"
StatusGui.MarginX := 12
StatusGui.MarginY := 7
StatusGui.SetFont("s10 Bold", "Microsoft YaHei")
StatusLabel := StatusGui.AddText("w148 Center", "快捷键已开启  ·  Esc")
; 先显示实际窗口，自检与正常启动共用同一条显示路径。
UpdateHotkeyStatus()
MonitorGetWorkArea(MonitorGetPrimary(), &WorkLeft, &WorkTop, &WorkRight, &WorkBottom)
StatusX := Max(WorkLeft, WorkRight - Round(190 * A_ScreenDPI / 96))
Managed := A_Args.Length && A_Args[1] = "--managed"
if !Managed
    StatusGui.Show("NA AutoSize x" StatusX " y" (WorkTop + 16))
if !Managed && !DllCall("IsWindowVisible", "Ptr", StatusGui.Hwnd, "Int")
    throw Error("快捷键浮窗未能显示")
; 旧系统不支持透明效果时仍然保留状态显示。
try WinSetTransparent(235, StatusGui.Hwnd)

; 只记录最近输入时间，透传原键，不保存文字。
loop 8
    Hotkey("~*$F" A_Index, FunctionPressed)

FunctionPressed(*) {
    SoloInput(1)
    ClearRecentInput()
}

for bounds in [[8,8], [13,13], [32,32], [48,48], [53,57], [65,90], [96,105], [186,192], [219,222], [229,229]] {
    loop bounds[2] - bounds[1] + 1
        Hotkey("~*$vk" Format("{:02X}", bounds[1] + A_Index - 1), MarkTyping.Bind(bounds[1] + A_Index - 1))
}

IsGameAltKey(hotkey, alt) {
    return alt && (hotkey = 0x44 || hotkey = 0x51 || hotkey = 0x54)  ; D, Q, T
}

MarkTyping(hotkey := "", *) {
    global TypingUntil, TypingWindow
    if IsGameAltKey(hotkey, GetKeyState("Alt", "P") || GetKeyState("Alt")) {
        if hotkey = 0x44 || hotkey = 0x51
            SoloInput(hotkey)
        ClearRecentInput()
        return
    }
    TypingWindow := WinExist("A")
    TypingUntil := A_TickCount + 1000
}

ClearRecentInput() {
    global TypingUntil, TypingWindow
    TypingUntil := 0
    TypingWindow := 0
}

CheckGameSwitch(hwnd, isGame) {
    global TypingWindow
    if hwnd && hwnd != TypingWindow && isGame
        ClearRecentInput()
}

RecentInput() {
    global TypingUntil, TypingWindow
    if A_TickCount >= TypingUntil
        return false
    hwnd := WinExist("A")
    if hwnd && hwnd != TypingWindow {
        try CheckGameSwitch(hwnd, RegExMatch(WinGetTitle(hwnd), "i)^梦幻西游\s*ONLINE"))
    }
    return A_TickCount < TypingUntil
}

TypingActive() {
    recent := RecentInput()
    return recent || TextFocused()
}

TextFocused() {
    info := Buffer(24 + 6 * A_PtrSize, 0)
    NumPut("UInt", info.Size, info)
    if !DllCall("GetGUIThreadInfo", "UInt", 0, "Ptr", info)
        return false
    if NumGet(info, 8 + 5 * A_PtrSize, "Ptr")
        return true
    focus := NumGet(info, 8 + A_PtrSize, "Ptr")
    name := Buffer(256, 0)
    return focus && DllCall("GetClassNameW", "Ptr", focus, "Ptr", name, "Int", 128)
        && RegExMatch(StrGet(name, "UTF-16"), "i)^(Edit|RichEdit|Scintilla)")
}

if A_Args.Length && A_Args[1] = "--self-test" {
    SoloWindow := 123
    if HotkeyState() != "hero"
        ExitApp(16)
    SoloStep := NextSoloStep(0, 1)
    if HotkeyState() != "pet"
        ExitApp(17)
    SoloWindow := 0
    SoloStep := 0
    for pet in [0x44, 0x51] {
        if NextSoloStep(0, pet) != 0 || NextSoloStep(NextSoloStep(0, 1), pet) != pet
            ExitApp(14)
    }
    if NextSoloStep(1, 0x54) != 1 || NextSoloStep(1, 1) != 1
        ExitApp(15)
    for code in [0x44, 0x51, 0x54] {
        if !IsGameAltKey(code, true) || IsGameAltKey(code, false)
            ExitApp(13)
    }
    if !IsOtherGame(100, 200, "梦幻西游 ONLINE - 角色")
        ExitApp(11)
    if IsOtherGame(100, 100, "梦幻西游 ONLINE") || IsOtherGame(100, 200, "记事本")
        ExitApp(12)
    MarkTyping()
    if !TypingActive()
        ExitApp(4)
    FunctionPressed()
    if TypingUntil
        ExitApp(5)
    for button in ["left", "right"] {
        MarkTyping()
        CancelOperation(button)
        if TypingUntil
            ExitApp(6)
    }
    MarkTyping()
    TypingWindow := 100
    CheckGameSwitch(100, true)
    CheckGameSwitch(200, false)
    if !TypingUntil
        ExitApp(7)
    CheckGameSwitch(200, true)
    if TypingUntil
        ExitApp(8)
    if !BeginOperation("battle") || HotkeyState() != "battle"
        ExitApp(9)
    EndOperation()
    BeginOperation("team")
    CancelOperation("left")
    if ShouldStop() || HotkeyState() != "team"
        ExitApp(10)
    EndOperation()
    ToggleHotkeys()
    if !A_IsSuspended || !InStr(StatusLabel.Text, "已关闭")
        ExitApp(2)
    ToggleHotkeys()
    if A_IsSuspended || InStr(StatusLabel.Text, "已关闭")
        ExitApp(3)
    ExitApp(0)
}
ToolTip("梦幻快捷键已启动 · Esc 切换")
SetTimer(() => ToolTip(), -2200)
; 从托盘菜单暂停或恢复也要同步。
SetTimer(UpdateHotkeyStatus, 250)

HotkeyState() {
    global RunningMode, SoloWindow, SoloStep
    if A_IsSuspended
        return "off"
    if SoloWindow
        return SoloStep = 0 ? "hero" : "pet"
    if RunningMode != ""
        return RunningMode
    if RecentInput()
        return "typing"
    return TextFocused() ? "focus" : "on"
}

UpdateHotkeyStatus() {
    global StatusLabel
    static lastState := ""
    static labels := Map("on", "快捷键已开启", "off", "快捷键已关闭",
        "typing", "打字保护中", "focus", "输入框保护中",
        "hero", "等待人物 F1–F8", "pet", "等待宠物 Alt+D/Q",
        "battle", "正在执行战斗", "team", "正在组队选人")
    state := HotkeyState()
    if state = lastState
        return
    static colors := Map("off", "FF9292", "on", "65EDB2", "typing", "FFD479",
        "focus", "FFD479", "hero", "83CAFF", "pet", "83CAFF", "battle", "83CAFF", "team", "83CAFF")
    color := colors[state]
    StatusLabel.SetFont("c" color)
    StatusLabel.Text := labels[state] "  ·  Esc"
    StatusLabel.Redraw()
    A_IconTip := StatusLabel.Text
    lastState := state
}


; ====================
; ESC 开关
; ====================

#SuspendExempt

#HotIf !WinActive("MHXY-Market-Selection")
$Esc:: {
    global Managed, StatusGui
    hwnd := StatusGui.Hwnd
    if Managed && DllCall("GetPropW", "Ptr", hwnd, "Str", "MHXY.Market", "Ptr") {
        if !KeyWait("Esc", "T1") {
            if DllCall("GetPropW", "Ptr", hwnd, "Str", "MHXY.Market", "Ptr")
                DllCall("SetPropW", "Ptr", hwnd, "Str", "MHXY.Hold", "Ptr", 1)
            KeyWait("Esc")
            return
        }
        ToggleHotkeys()
        return
    }
    ToggleHotkeys()
    KeyWait("Esc")
}
#HotIf

ToggleHotkeys() {
    global CancelRequested

    Suspend(-1)

    if A_IsSuspended
        CancelRequested := true

    UpdateHotkeyStatus()
}

#SuspendExempt False


; ====================
; 快捷键
; ====================

#HotIf TypingActive()
~1::MarkTyping()
~2::MarkTyping()
~3::MarkTyping()
~4::MarkTyping()
#HotIf
1::OperateAll("!q")
2::OperateAll("!d")
3::JoinTeam()
4::SelectFirstOption()


; ====================
; 鼠标停止操作
; ====================

~*LButton::CancelOperation("left")
~*RButton::CancelOperation("right")

CancelOperation(button) {
    global RunningMode, CancelRequested
    ClearRecentInput()

    if RunningMode = ""
        return

    global SoloWindow
    if button = "left" && SoloWindow && WinActive("ahk_id " SoloWindow)
        return
    ; 组队时允许正常点击左键
    if RunningMode = "team" && button = "left"
        return

    CancelRequested := true

    ToolTip("操作已停止")
    SetTimer(() => ToolTip(), -1000)
}


; ====================
; 操作状态管理
; ====================

BeginOperation(mode) {
    global RunningMode, CancelRequested

    if RunningMode != ""
        return false

    CancelRequested := false
    RunningMode := mode
    return true
}

ShouldStop() {
    global CancelRequested
    return CancelRequested || A_IsSuspended
}

EndOperation() {
    global RunningMode
    RunningMode := ""
}


; ====================
; 人物 + 宠物操作
; ====================

IsOtherGame(previous, target, title) {
    return target && target != previous && RegExMatch(title, "i)^梦幻西游\s*ONLINE(?:$|[\s（(-])")
}

NextSoloStep(step, key) {
    if step = 0 && key = 1
        return 1
    if step = 1 && (key = 0x44 || key = 0x51)
        return key
    return step
}

SoloInput(key) {
    global SoloWindow, SoloStep
    if SoloWindow && WinActive("ahk_id " SoloWindow) && !ShouldStop() && !TextFocused()
        SoloStep := NextSoloStep(SoloStep, key)
}

OtherClient(origin) {
    ; WinGetList returns topmost first. Ignore the assistant, chat and task switcher.
    for hwnd in WinGetList() {
        try {
            if IsOtherGame(origin, hwnd, WinGetTitle(hwnd))
                && WinGetProcessPath(hwnd) = WinGetProcessPath(origin)
                return hwnd
        }
    }
    return 0
}

ActivateClient(source, target) {
    Loop 3 {
        if ShouldStop() || !WinExist("ahk_id " target)
            return false
        if WinActive("ahk_id " target)
            return true
        if !WinActive("ahk_id " source)
            return false
        WinActivate("ahk_id " target)
        if WinWaitActive("ahk_id " target,, 0.35)
            return true
    }
    return false
}

WaitForSolo(target) {
    global SoloStep
    started := A_TickCount
    while A_TickCount - started < 30000 {
        Sleep(25)
        if ShouldStop() || !WinActive("ahk_id " target)
            return false
        if SoloStep > 1 && !GetKeyState("Alt", "P") && !GetKeyState(Chr(SoloStep), "P")
            return true
    }
    return false
}

FinishSolo(origin, target, manual) {
    global SoloWindow, SoloStep
    SoloStep := 0
    ; Arm before activation so even an immediate F key is observed.
    SoloWindow := manual ? target : 0
    try {
        if !ActivateClient(origin, target)
            return
        if manual {
            if !WaitForSolo(target)
                return
        } else {
            Loop 2 {
                Sleep(150)
                if ShouldStop() || !WinActive("ahk_id " target) || TextFocused()
                    return
                Send("!d")
            }
        }
        Sleep(150)
        if !ShouldStop() && WinActive("ahk_id " target)
            && IsOtherGame(target, origin, WinGetTitle(origin))
            && WinGetProcessPath(origin) = WinGetProcessPath(target)
            ActivateClient(target, origin)
    } finally {
        SoloWindow := 0
        SoloStep := 0
    }
}

OperateAll(key) {
    origin := WinExist("A")
    if !origin || !IsOtherGame(0, origin, WinGetTitle(origin)) || !BeginOperation("battle")
        return
    try {
        target := OtherClient(origin)
        Loop 4 {
            Loop 2 {
                if ShouldStop() || !WinActive("ahk_id " origin)
                    return
                Send(key)
                Sleep(100)
            }
            if ShouldStop() || !WinActive("ahk_id " origin)
                return
            Send("^{Tab}")
            Sleep(150)
        }
        if target && !ShouldStop() && WinActive("ahk_id " origin)
            && IsOtherGame(origin, target, WinGetTitle(target))
            && WinGetProcessPath(origin) = WinGetProcessPath(target)
            FinishSolo(origin, target, key = "!q")
    } catch TargetError {
        ; A game window closed during the operation. Never send to a replacement.
        return
    } finally {
        EndOperation()
    }
}


; ====================
; 组队，手动选择目标
; ====================

JoinTeam() {
    if !BeginOperation("team")
        return

    try {
        Loop 4 {
            if ShouldStop()
                return
            Send("!y")
            Sleep(50)
            if ShouldStop()
                return
            Send("!t")

            while !GetKeyState("LButton", "P") {
                if ShouldStop()
                    return

                Sleep(20)
            }

            KeyWait("LButton")
            Sleep(300)

            if ShouldStop()
                return

            Send("^{Tab}")
            Sleep(300)
        }
    } finally {
        EndOperation()
    }
}


; ====================
; 移动到第一个对话选项
; ====================

SelectFirstOption() {
    MouseMove(250, 466, 0)
}
