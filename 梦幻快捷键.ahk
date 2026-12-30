#Requires AutoHotkey v2.0
#SingleInstance Force

CoordMode("Mouse", "Client")

RunningMode := ""
CancelRequested := false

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
TypingUntil := 0
AfterFunction := false
loop 8
    Hotkey("~*$F" A_Index, FunctionPressed)

FunctionPressed(*) {
    global TypingUntil, AfterFunction
    TypingUntil := 0
    AfterFunction := true
}

for bounds in [[8,8], [13,13], [32,32], [48,48], [53,57], [65,90], [96,105], [186,192], [219,222], [229,229]] {
    loop bounds[2] - bounds[1] + 1
        Hotkey("~*$vk" Format("{:02X}", bounds[1] + A_Index - 1), MarkTyping)
}

MarkTyping(*) {
    global TypingUntil, AfterFunction
    AfterFunction := false
    TypingUntil := A_TickCount + 1000
}

TypingActive() {
    global TypingUntil, AfterFunction
    if AfterFunction && RegExMatch(A_PriorKey, "^F[1-8]$")
        return false
    if A_TickCount < TypingUntil
        return true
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
    MarkTyping()
    if !TypingActive()
        ExitApp(4)
    FunctionPressed()
    if TypingUntil || !AfterFunction
        ExitApp(5)
    MarkTyping()
    if AfterFunction || !TypingActive()
        ExitApp(6)
    ToggleHotkeys()
    if !A_IsSuspended || !InStr(StatusLabel.Text, "已关闭")
        ExitApp(2)
    ToggleHotkeys()
    if A_IsSuspended || !InStr(StatusLabel.Text, "已开启")
        ExitApp(3)
    ExitApp(0)
}
ToolTip("梦幻快捷键已启动 · Esc 切换")
SetTimer(() => ToolTip(), -2200)
; 从托盘菜单暂停或恢复也要同步。
SetTimer(UpdateHotkeyStatus, 250)

UpdateHotkeyStatus() {
    global StatusLabel
    static lastState := -1
    suspended := A_IsSuspended
    if suspended = lastState
        return
    StatusLabel.SetFont(suspended ? "cFF9292" : "c65EDB2")
    StatusLabel.Text := suspended ? "快捷键已关闭  ·  Esc" : "快捷键已开启  ·  Esc"
    StatusLabel.Redraw()
    A_IconTip := StatusLabel.Text
    lastState := suspended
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

~LButton::CancelOperation("left")
~RButton::CancelOperation("right")

CancelOperation(button) {
    global RunningMode, CancelRequested

    if RunningMode = ""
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

OperateAll(key) {
    if !BeginOperation("battle")
        return

    try {
        Loop 4 {
            if ShouldStop()
                return

            Send(key)
            Sleep(200)

            if ShouldStop()
                return

            Send(key)
            Sleep(200)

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
            Sleep(300)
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
