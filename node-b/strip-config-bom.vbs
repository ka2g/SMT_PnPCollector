' config.json UTF-8 BOM 제거 (Win7 메모장 저장 대응)
Option Explicit

Dim fso, path, stream, text, out
Set fso = CreateObject("Scripting.FileSystemObject")
path = fso.GetParentFolderName(WScript.ScriptFullName) & "\config.json"

If Not fso.FileExists(path) Then
  WScript.Echo "config.json not found"
  WScript.Quit 1
End If

' ADODB Stream: UTF-8 읽기 (BOM 자동 처리되는 경우가 많음)
Dim ado
Set ado = CreateObject("ADODB.Stream")
ado.Type = 2 ' text
ado.Charset = "utf-8"
ado.Open
ado.LoadFromFile path
text = ado.ReadText
ado.Close

' 문자열 선두 BOM 문자 제거
If Len(text) > 0 Then
  If AscW(Left(text, 1)) = &HFEFF Then
    text = Mid(text, 2)
  End If
End If

' 첫 글자가 { 인지 확인
text = Trim(text)
If Left(text, 1) <> "{" Then
  WScript.Echo "ERROR: config does not start with { — check file encoding"
  WScript.Quit 1
End If

' UTF-8 without BOM 으로 저장
Set ado = CreateObject("ADODB.Stream")
ado.Type = 2
ado.Charset = "utf-8"
ado.Open
ado.WriteText text

Dim bin
Set bin = CreateObject("ADODB.Stream")
bin.Type = 1 ' binary
bin.Open
ado.Position = 3 ' skip EF BB BF that ADODB often writes
ado.CopyTo bin
bin.SaveToFile path, 2 ' overwrite
bin.Close
ado.Close

WScript.Echo "OK: BOM removed, config.json rewritten as UTF-8"
WScript.Quit 0
