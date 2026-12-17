#define Version "1.0.0"
[Setup]
AppId={{27A66B86-BE13-4BF7-9AB5-5E255761C37E}
AppName=broVMS
AppVersion={#Version}
AppVerName=broVMS {#Version}
AppPublisher=broTech
AppSupportURL=https://github.com/adilek96/brovms
DefaultDirName={localappdata}\Programs\broVMS
DefaultGroupName=broVMS
DisableProgramGroupPage=yes
DisableWelcomePage=no
DisableDirPage=no
UsePreviousAppDir=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
UninstallDisplayName=broVMS
UninstallDisplayIcon={app}\broVMS.exe
AppMutex=Local\broVMS.Desktop.1
CloseApplications=no
WizardStyle=modern
WizardImageFile=..\build\wizard164.bmp
WizardSmallImageFile=..\build\wizard55.bmp
SetupIconFile=..\build\broVMS.ico
OutputDir=..\dist
OutputBaseFilename=broVMS-Setup-{#Version}-x64
VersionInfoVersion={#Version}.0
VersionInfoCompany=broTech
VersionInfoDescription=broVMS • Установка системы видеонаблюдения
Compression=lzma2/fast
SolidCompression=yes
SetupLogging=yes
[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
[Messages]
ru.WelcomeLabel1=Установка broVMS
ru.WelcomeLabel2=Видеонаблюдение, запись и аналитика на вашем компьютере.%n%nМастер установит приложение, сервер и пять моделей анализа видео. Дополнительные загрузки не требуются.%n%nПеред обновлением завершите broVMS через значок в области уведомлений.
ru.FinishedLabel=broVMS установлен. При первом запуске создайте администратора. Папки для видео и аналитики можно выбрать в разделе «Настройки».%n%nПосле закрытия вкладки сервер продолжает работу. Для выхода используйте меню значка broVMS в области уведомлений.
[CustomMessages]
ru.Desktop=Создать ярлык на рабочем столе
en.Desktop=Create a desktop shortcut
ru.Auto=Запускать сервер в фоне при входе в Windows
en.Auto=Start the server in the background at sign-in
ru.Launch=Открыть broVMS
en.Launch=Open broVMS
[Tasks]
Name: desktop; Description: "{cm:Desktop}"
Name: startup; Description: "{cm:Auto}"; Flags: unchecked
[Files]
Source: "..\build\app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__\*,*.pyc"
[Icons]
Name: "{group}\broVMS"; Filename: "{app}\broVMS.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\broVMS"; Filename: "{app}\broVMS.exe"; WorkingDir: "{app}"; Tasks: desktop
Name: "{userstartup}\broVMS"; Filename: "{app}\broVMS.exe"; Parameters: "--background"; WorkingDir: "{app}"; Tasks: startup
[InstallDelete]
Type: files; Name: "{userstartup}\broVMS.lnk"; Tasks: not startup
[Run]
Filename: "{app}\broVMS.exe"; Description: "{cm:Launch}"; Flags: nowait postinstall skipifsilent
