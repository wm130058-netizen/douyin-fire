Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = dir

If Not fso.FileExists(dir & "\.venv\Scripts\pythonw.exe") Then
    shell.Run """" & dir & "\start.bat""", 1, False
Else
    shell.Run """" & dir & "\start.bat""", 0, False
End If