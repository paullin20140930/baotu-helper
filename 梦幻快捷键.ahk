#Requires AutoHotkey v2.0
#SingleInstance Force
#MaxThreadsPerHotkey 1

CoordMode("Mouse", "Client")

PairA := 0
PairB := 0
PairPidA := 0
PairPidB := 0
for argIndex, argValue in A_Args {
    if argValue = "--pair" {
        if A_Args.Length != argIndex + 4
            ExitApp(20)
        PairA := Integer(A_Args[argIndex+1])
        PairPidA := Integer(A_Args[argIndex+2])
        PairB := Integer(A_Args[argIndex+3])
        PairPidB := Integer(A_Args[argIndex+4])
        if !PairA || !PairB || PairA = PairB || !PairPidA || !PairPidB
            ExitApp(20)
    }
}

RunningMode := ""
BattleTrace := ""
SoloWindow := 0
SoloStep := 0
CancelRequested := false
TypingUntil := 0
TypingWindow := 0
ChatWindow := 0

; 常驻状态栏：不激活窗口，分层窗口配合 WS_EX_TRANSPARENT 让鼠标穿透。
StatusGui := Gui("+AlwaysOnTop -Caption +ToolWindow +E0x08000020", "梦幻快捷键状态")
StatusGui.BackColor := "16232F"
StatusGui.MarginX := 12
StatusGui.MarginY := 7
StatusGui.SetFont("s10 Bold", "Microsoft YaHei")
StatusLabel := StatusGui.AddText("w210 Center", "快捷键已开启  ·  Esc")
; 先显示实际窗口，自检与正常启动共用同一条显示路径。
UpdateHotkeyStatus()
MonitorGetWorkArea(MonitorGetPrimary(), &WorkLeft, &WorkTop, &WorkRight, &WorkBottom)
StatusX := Max(WorkLeft, WorkRight - Round(252 * A_ScreenDPI / 96))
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

GameChatActive() {
    try {
        hwnd := WinExist("A")
        return hwnd && IsOtherGame(0, hwnd, WinGetTitle(hwnd))
    }
    return false
}

StartChat(hwnd) {
    global ChatWindow
    ClearRecentInput()
    ChatWindow := hwnd
}

ChatInput(hwnd, hotkey) {
    global ChatWindow
    if !ChatWindow || hwnd != ChatWindow
        return false
    if hotkey = 13 {
        ChatWindow := 0
        ClearRecentInput()
    }
    return true
}

MarkTyping(hotkey := "", *) {
    global TypingUntil, TypingWindow
    if ChatWindow && ChatInput(WinExist("A"), hotkey)
        return
    if IsGameAltKey(hotkey, GetKeyState("Alt", "P") || GetKeyState("Alt")) {
        if hotkey = 0x44 || hotkey = 0x51 {
            SoloInput(hotkey)
            ClearRecentInput()
            ; Keep this hotkey thread alive until physical release; ignore auto-repeat.
            KeyWait("vk" Format("{:02X}", hotkey))
        } else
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
    global TypingWindow, ChatWindow
    if hwnd && hwnd != ChatWindow && isGame
        ChatWindow := 0
    if hwnd && hwnd != TypingWindow && isGame
        ClearRecentInput()
}

RecentInput(hwnd := 0) {
    global TypingUntil, TypingWindow, ChatWindow
    if !ChatWindow && A_TickCount >= TypingUntil
        return false
    if !hwnd
        hwnd := WinExist("A")
    if ChatWindow && hwnd = ChatWindow
        return true
    if hwnd && (ChatWindow || hwnd != TypingWindow) {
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
    PairA := 100
    PairB := 200
    if OtherClient(100) != 200 || OtherClient(300) || PairReady(false)
        ExitApp(21)
    PairA := PairB := 0
    if !PairReady(false)
        ExitApp(22)
    traceFile := A_Temp "\MHXY-hotkey-test-" DllCall("GetCurrentProcessId") ".log"
    BattleTrace := "自检开始"
    TraceOne("切回成功")
    FlushOne(traceFile)
    if BattleTrace != "" || !FileExist(traceFile) || !InStr(FileRead(traceFile, "UTF-8"), "切回成功")
        ExitApp(18)
    FileDelete(traceFile)
    TraceOne("未启用")
    if BattleTrace != ""
        ExitApp(19)
    SoloWindow := 123
    if HotkeyState() != "hero"
        ExitApp(16)
    SoloStep := NextSoloStep(0, 1)
    if HotkeyState() != "pet"
        ExitApp(17)
    SoloWindow := 0
    SoloStep := 0
    for pet in [0x44, 0x51] {
        for hero in [1, 0x44, 0x51] {
            if NextSoloStep(0, hero) != 1 || NextSoloStep(NextSoloStep(0, hero), pet) != pet
                ExitApp(14)
        }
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
    ; Exercise chat with no timer and no dependency on a foreground desktop.
    StartChat(100)
    if !ChatInput(100, "") || ChatInput(200, "") || !RecentInput(100) || TypingUntil
        ExitApp(24)
    ChatInput(100, 13)
    if ChatWindow || TypingUntil
        ExitApp(25)
    StartChat(100)
    CheckGameSwitch(200, true)
    if ChatWindow
        ExitApp(26)
    for button in ["left", "right"] {
        StartChat(100)
        CancelOperation(button)
        if ChatWindow
            ExitApp(27)
    }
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
        "hero", "等待人物 F键/Alt+D/Q", "pet", "等待宠物 Alt+D/Q",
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

#HotIf !WinActive("MHXY-Market-Selection") && !WinActive("梦幻助手 · 计算器")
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

; Pass the physical # through to game chat, including when already typing.
#HotIf GameChatActive()
~$+3::StartChat(WinExist("A"))
#HotIf TypingActive()
~1::MarkTyping()
~2::MarkTyping()
~3::MarkTyping()
~4::MarkTyping()
#HotIf !WinActive("梦幻助手 · 计算器") && (!PairA || WinActive("ahk_id " PairA))
1::OperateAll("!q")
2::OperateAll("!d")
3::JoinTeam()
#HotIf !WinActive("梦幻助手 · 计算器")
4::SelectFirstOption()
#HotIf


; ====================
; 鼠标停止操作
; ====================

~*LButton::CancelOperation("left")
~*RButton::CancelOperation("right")

CancelOperation(button) {
    global RunningMode, CancelRequested, ChatWindow
    ChatWindow := 0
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
    TraceOne("鼠标取消 " button)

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
    global CancelRequested, RunningMode
    if CancelRequested || A_IsSuspended
        return true
    if PairA && (RunningMode = "battle" || RunningMode = "team")
        return !PairReady() || (RunningMode = "team" && !WinActive("ahk_id " PairA))
    return false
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

; Only shortcut 1 starts a trace. No disk writes while waiting for user input.
TraceOne(detail) {
    global BattleTrace
    if BattleTrace = ""
        return
    try {
        BattleTrace .= FormatTime(, "HH:mm:ss") "." A_MSec "  " detail
            . "  前台=" DllCall("GetForegroundWindow", "Ptr") "`r`n"
    }
}

FlushOne(path := "") {
    global BattleTrace
    batch := BattleTrace
    BattleTrace := ""
    if batch = ""
        return
    try {
        if path = "" {
            DirCreate(A_AppData "\MHXY")
            path := A_AppData "\MHXY\hotkey1.log"
        }
        if FileExist(path) && FileGetSize(path) >= 262144
            FileMove(path, path ".old", 1)
        FileAppend(batch, path, "UTF-8")
    }
}

NextSoloStep(step, key) {
    if step = 0 && (key = 1 || key = 0x44 || key = 0x51)
        return 1
    if step = 1 && (key = 0x44 || key = 0x51)
        return key
    return step
}

SoloInput(key) {
    global SoloWindow, SoloStep
    if !SoloWindow
        return
    if !WinActive("ahk_id " SoloWindow)
        TraceOne("忽略操作键：单开窗口失焦")
    else if ShouldStop()
        TraceOne("忽略操作键：已停止")
    else if TextFocused()
        TraceOne("忽略操作键：输入框有焦点")
    else {
        previous := SoloStep
        SoloStep := NextSoloStep(SoloStep, key)
        action := key = 1 ? "人物 F1-F8" : (previous = 0 ? "人物 Alt+" : "宠物 Alt+") Chr(key)
        TraceOne(action "，阶段 " previous " -> " SoloStep)
    }
}

PairReady(warn := true) {
    if !PairA
        return true
    try {
        if WinGetPID(PairA) = PairPidA && WinGetPID(PairB) = PairPidB
            && IsOtherGame(0, PairA, WinGetTitle(PairA))
            && IsOtherGame(PairA, PairB, WinGetTitle(PairB))
            && WinGetProcessPath(PairA) = WinGetProcessPath(PairB)
            return true
    }
    if warn {
        ToolTip("固定窗口失效，请在快捷键页重新绑定 A / B")
        SetTimer(() => ToolTip(), -3000)
    }
    return false
}

OtherClient(origin) {
    if PairA
        return origin = PairA ? PairB : 0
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
        if ShouldStop() || !WinExist("ahk_id " target) {
            TraceOne(ShouldStop() ? "激活中断：已停止" : "激活中断：目标窗口不存在")
            return false
        }
        if WinActive("ahk_id " target)
            return true
        if !WinActive("ahk_id " source) {
            TraceOne("激活中断：原前台窗口失焦，预期=" source)
            return false
        }
        TraceOne("激活尝试 " A_Index "/3，目标=" target)
        WinActivate("ahk_id " target)
        if WinWaitActive("ahk_id " target,, 0.35)
            return true
        TraceOne("激活等待超时，目标=" target)
    }
    return false
}

WaitForSolo(target) {
    global SoloStep
    started := A_TickCount
    while A_TickCount - started < 30000 {
        Sleep(25)
        if ShouldStop() || !WinActive("ahk_id " target) {
            TraceOne("等待中断，阶段=" SoloStep "，已停止=" ShouldStop())
            return false
        }
        if SoloStep > 1 && !GetKeyState("Alt", "P") && !GetKeyState(Chr(SoloStep), "P")
            return true
    }
    TraceOne("等待超时，阶段=" SoloStep "，Alt按住=" GetKeyState("Alt", "P")
        . "，宠物键按住=" (SoloStep > 1 && GetKeyState(Chr(SoloStep), "P")))
    return false
}

FinishSolo(origin, target, manual) {
    global SoloWindow, SoloStep
    SoloStep := 0
    ; Arm before activation so even an immediate F key is observed.
    SoloWindow := manual ? target : 0
    try {
        if !ActivateClient(origin, target) {
            TraceOne("切入单开失败")
            return
        }
        if manual {
            TraceOne("已进入单开，等待人物 F1-F8 或 Alt+D/Q")
            if !WaitForSolo(target)
                return
            TraceOne("宠物组合键已松开，等待切回")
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
            && WinGetProcessPath(origin) = WinGetProcessPath(target) {
            returned := ActivateClient(target, origin)
            TraceOne(returned ? "切回成功" : "切回失败")
        } else {
            TraceOne("切回前校验未通过，已停止=" ShouldStop() "，原窗口=" origin "，单开=" target)
        }
    } finally {
        SoloWindow := 0
        SoloStep := 0
    }
}

OperateAll(key) {
    global BattleTrace, CancelRequested
    origin := WinExist("A")
    if PairA && (origin != PairA || !PairReady())
        return
    if !origin || !IsOtherGame(0, origin, WinGetTitle(origin)) || !BeginOperation("battle")
        return
    try {
        if key = "!q"
            BattleTrace := "`r`n" FormatTime(, "yyyy-MM-dd HH:mm:ss") "  快捷键1 原窗口=" origin "`r`n"
        target := OtherClient(origin)
        TraceOne("单开目标=" target)
        Loop 4 {
            TraceOne("四开操作 " A_Index "/4")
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
        else
            TraceOne("未进入单开：无目标或切换前校验失败")
    } catch TargetError {
        TraceOne("窗口已失效")
        ; A game window closed during the operation. Never send to a replacement.
        return
    } finally {
        if key = "!q" {
            TraceOne("操作结束，取消=" CancelRequested "，暂停=" A_IsSuspended)
            FlushOne()
        }
        EndOperation()
    }
}


; ====================
; 组队，手动选择目标
; ====================

JoinTeam() {
    if PairA && (!WinActive("ahk_id " PairA) || !PairReady())
        return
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
