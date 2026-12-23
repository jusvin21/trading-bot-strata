' make_shortcut.vbs - run once. Puts an "NSE Paper Bot" icon on the Desktop and in the
' Start menu. Both open "NSE Paper Bot.vbs" (start the app if needed, then open it).
' Safe to run again: it just overwrites the two shortcuts.
Option Explicit
Dim sh, fso, here, places, p, lnk
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)

places = Array(sh.SpecialFolders("Desktop"), sh.SpecialFolders("Programs"))
For Each p In places
  Set lnk = sh.CreateShortcut(p & "\NSE Paper Bot.lnk")
  lnk.TargetPath = sh.ExpandEnvironmentStrings("%WINDIR%\System32\wscript.exe")
  lnk.Arguments = """" & here & "\NSE Paper Bot.vbs"""
  lnk.WorkingDirectory = here
  lnk.IconLocation = here & "\assets\app.ico,0"
  lnk.Description = "Open the NSE Paper Bot app (paper trading, real prices)"
  lnk.Save
Next
WScript.Echo "Done. Look for the NSE Paper Bot icon on your Desktop and in the Start menu."
