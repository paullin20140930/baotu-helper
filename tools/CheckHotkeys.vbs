Option Explicit
Dim sh, fs, base, choice, prog, cmd, exe, re, matches, msg, arg, file, stream, first, ver
Set sh = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
base = fs.GetParentFolderName(WScript.ScriptFullName)

Function ReadKey(key)
    On Error Resume Next
    ReadKey = sh.RegRead(key)
    If Err.Number <> 0 Then ReadKey = ""
    On Error GoTo 0
End Function

choice = ReadKey("HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.ahk\UserChoice\Progid")
prog = ReadKey("HKCR\.ahk\")
msg = "Windows .ahk association: " & prog & vbCrLf & "User override: " & choice & vbCrLf
If choice <> "" Then prog = choice
cmd = ""
If prog <> "" Then cmd = ReadKey("HKCR\" & prog & "\shell\open\command\")
msg = msg & "Open command: " & cmd & vbCrLf
Set re = New RegExp
re.Pattern = "^\s*""?([^""]+?\.exe)(""|\s|$)"
re.IgnoreCase = True
Set matches = re.Execute(cmd)
If matches.Count > 0 Then
    exe = sh.ExpandEnvironmentStrings(matches(0).SubMatches(0))
    If fs.FileExists(exe) Then
        msg = msg & "Open program version: " & fs.GetFileVersion(exe) & vbCrLf
    Else
        msg = msg & "Program path not found or not absolute." & vbCrLf
    End If
End If

arg = fs.BuildPath(base, "Hotkeys.ahk")
If WScript.Arguments.Count > 0 Then arg = WScript.Arguments(0)
If LCase(fs.GetExtensionName(arg)) = "ahk" And fs.FileExists(arg) Then
    Set stream = CreateObject("ADODB.Stream")
    stream.Type = 2
    stream.Charset = "utf-8"
    stream.Open
    stream.LoadFromFile arg
    first = Split(stream.ReadText(120), vbLf)(0)
    stream.Close
    first = Replace(Replace(first, vbCr, ""), ChrW(&HFEFF), "")
    msg = msg & vbCrLf & "File: " & fs.GetFileName(arg) & vbCrLf & "Line 1: " & first & vbCrLf
    If first = "#Requires AutoHotkey v2.0" Then
        msg = msg & "First line matches the original."
    Else
        msg = msg & "First line differs from the original."
    End If
End If
MsgBox msg, vbInformation, "AutoHotkey - read-only check"
