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
; 在隐藏窗口上测试两种状态，不发送键盘或鼠标事件。
if A_Args.Length && A_Args[1] = "--self-test" {
    Suspend(true)
    UpdateHotkeyStatus()
    if !A_IsSuspended || !InStr(StatusLabel.Text, "已关闭")
        ExitApp(2)
    Suspend(false)
    UpdateHotkeyStatus()
    if A_IsSuspended || !InStr(StatusLabel.Text, "已开启")
        ExitApp(3)
    ExitApp(0)
}
StatusGui.Show("Hide AutoSize")
StatusGui.GetPos(,, &StatusWidth)
MonitorGetWorkArea(MonitorGetPrimary(), , &WorkTop, &WorkRight)
StatusGui.Show("NA x" (WorkRight - StatusWidth - 16) " y" (WorkTop + 16))
WinSetTransparent(235, StatusGui.Hwnd)
UpdateHotkeyStatus()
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
    lastState := suspended
}


; ====================
; ESC 开关
; ====================

#SuspendExempt

Esc:: {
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