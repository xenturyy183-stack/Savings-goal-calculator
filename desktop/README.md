# Windows desktop app

The desktop shortcut opens the live Savings Goal Planner in a standalone Microsoft Edge app
window. It uses the same hosted website, login, and savings data as the web and Android apps;
an internet connection and Microsoft Edge are required. It stores its browser sign-in
separately from your regular Edge profile.

## Create the shortcut

Download the Windows launcher from the planner website and open the downloaded
`SavingsGoalPlanner.cmd` file. It opens the planner in an Edge app window and keeps its
sign-in separate from your regular Edge profile.

To create a desktop shortcut manually, run this from the project root in PowerShell:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\desktop\create-shortcut.ps1
```

The shortcut is created at `desktop\dist\Savings Goal Planner.lnk`. Copy it to your Windows
desktop to launch the planner like a desktop app.
