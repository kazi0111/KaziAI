Set WshShell = WScript.CreateObject("WScript.Shell")

' ---------- ngrok ----------
ngrokCmd = "C:\KaziAI\ngrok.exe http --domain=bullseye-raking-untimed.ngrok-free.dev 8765"
WshShell.Run ngrokCmd, 0, False

' انتظار 4 ثانیه
WScript.Sleep 4000

' ---------- kazi server ----------
WshShell.Run "cmd /c start /min C:\KaziAI\run_kazi.bat", 0, False

' ---------- لاگ ----------
Set fso = CreateObject("Scripting.FileSystemObject")
Set f = fso.OpenTextFile("C:\KaziAI\kazi_startup.log", 8, True)
f.WriteLine Now() & " - KaziAI started OK"
f.Close
