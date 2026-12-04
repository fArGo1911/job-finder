' Starts a batch file with no window and waits for it; its exit code is returned. Used by Install-Parts.cmd (run by Task Scheduler) so the install
' shows no empty black console for minutes. Usage: wscript.exe //B //Nologo Run-Hidden.vbs "<batch file>" <argument>
Dim sh, cmd, rc
Set sh = CreateObject("WScript.Shell")
cmd = "cmd /c " & Chr(34) & Chr(34) & WScript.Arguments(0) & Chr(34)
If WScript.Arguments.Count > 1 Then cmd = cmd & " " & WScript.Arguments(1)
cmd = cmd & Chr(34)
rc = sh.Run(cmd, 0, True)
WScript.Quit rc
