' B collector — Win7 백그라운드 실행 (콘솔 숨김 + 트레이)
' 평소 이 VBS로 실행하세요. run-collector-b.bat 은 진단용입니다.
' SMT_PnP_Collector_ASM.exe 또는 SMT_PnP_Collector_B.exe

Option Explicit

Dim fso, shell, dir, exe

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)

If fso.FileExists(dir & "\SMT_PnP_Collector_ASM.exe") Then
  exe = dir & "\SMT_PnP_Collector_ASM.exe"
ElseIf fso.FileExists(dir & "\SMT_PnP_Collector_B.exe") Then
  exe = dir & "\SMT_PnP_Collector_B.exe"
Else
  MsgBox "Collector exe not found (ASM or B)." & vbCrLf & dir, vbCritical, "SMT PnP Collector B"
  WScript.Quit 1
End If

If Not fso.FileExists(dir & "\sql-wasm.wasm") Then
  MsgBox "sql-wasm.wasm not found next to exe." & vbCrLf & dir, vbCritical, "SMT PnP Collector B"
  WScript.Quit 1
End If

If Not fso.FileExists(dir & "\config.json") Then
  MsgBox "config.json not found next to exe." & vbCrLf & dir, vbCritical, "SMT PnP Collector B"
  WScript.Quit 1
End If

shell.CurrentDirectory = dir
' 0 = 창 숨김. 트레이 아이콘으로 상태 확인 / 종료
shell.Run """" & exe & """", 0, False
