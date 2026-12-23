' NSE Paper Bot.vbs - the one-click way to open the app.
'
' What it does, in order:
'   1. If the app is already running, just open it.
'   2. Otherwise start the server with NO black window (output goes to data\logs\server.log).
'   3. Wait until the server answers (up to 30 seconds) instead of guessing with a fixed delay.
'   4. Open the app in its own window (Microsoft Edge "app mode": no tabs, no address bar).
'      If Edge is not there, it opens in your normal browser.
'
' To stop the app: double-click "Stop NSE Paper Bot.bat".
' To see the server's messages live (for debugging): use run_app.bat instead.
Option Explicit
Dim sh, fso, here, i, ok
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = here

Const URL = "http://localhost:8000"

' Asks the server "are you alive?" and returns True only for a 200 OK answer.
Function ServerUp()
  Dim h
  On Error Resume Next
  Set h = CreateObject("MSXML2.ServerXMLHTTP.6.0")
  h.setTimeouts 1000, 1000, 1000, 1000
  h.open "GET", "http://127.0.0.1:8000/api/health", False
  h.send
  ServerUp = (Err.Number = 0)
  If ServerUp Then ServerUp = (h.status = 200)
  Err.Clear
  On Error GoTo 0
End Function

If Not ServerUp() Then
  If Not fso.FileExists(here & "\venv\Scripts\python.exe") Then
    MsgBox "First-time setup is needed." & vbCrLf & "Double-click run_app.bat once, then use this shortcut.", 48, "NSE Paper Bot"
    WScript.Quit
  End If
  If Not fso.FolderExists(here & "\data") Then fso.CreateFolder here & "\data"
  If Not fso.FolderExists(here & "\data\logs") Then fso.CreateFolder here & "\data\logs"

  ' 0 = hidden window, False = do not wait for it to finish (the server keeps running).
  sh.Run "cmd /c ""venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 > data\logs\server.log 2>&1""", 0, False

  ok = False
  For i = 1 To 60
    WScript.Sleep 500
    If ServerUp() Then
      ok = True
      Exit For
    End If
  Next
  If Not ok Then
    MsgBox "The app did not start within 30 seconds." & vbCrLf & "Open data\logs\server.log to see why, or run run_app.bat.", 16, "NSE Paper Bot"
    WScript.Quit
  End If
End If

' Open as an app window in Edge; fall back to the default browser.
On Error Resume Next
sh.Run "msedge --app=" & URL & " --window-size=1500,950", 1, False
If Err.Number <> 0 Then
  Err.Clear
  sh.Run URL, 1, False
End If
