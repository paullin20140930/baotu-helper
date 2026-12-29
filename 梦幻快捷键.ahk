#Requires AutoHotkey v2.0
#SingleInstance Force

CoordMode("Mouse", "Client")

RunningMode := ""
CancelRequested := false


; ====================
; ESC 开关
; ====================

#SuspendExempt

Esc:: {
    global CancelRequested

    Suspend(-1)

    if A_IsSuspended
        CancelRequested := true

    ToolTip(A_IsSuspended ? "脚本已关闭" : "脚本已开启")
    SetTimer(() => ToolTip(), -1500)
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