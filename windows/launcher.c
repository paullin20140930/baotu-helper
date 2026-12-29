#define UNICODE
#define _UNICODE
#undef _WIN32_WINNT
#define _WIN32_WINNT 0x0601
#include <windows.h>

static WCHAR folder[32768], executable[32768];
static WCHAR command[] = L"pythonw.exe -E -s -B app.pyw";

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, LPWSTR args, int show) {
    DWORD n = GetModuleFileNameW(NULL, folder, 32768);
    if (!n || n >= 32700) ExitProcess(1);
    while (n && folder[n-1] != L'\\') --n;
    folder[n] = 0;
    lstrcpyW(executable, folder);
    lstrcatW(executable, L"python\\pythonw.exe");
    STARTUPINFOW si = { .cb = sizeof(si) };
    PROCESS_INFORMATION pi = {0};
    if (!SetCurrentDirectoryW(folder) || GetFileAttributesW(L"app.pyw") == INVALID_FILE_ATTRIBUTES ||
        !CreateProcessW(executable, command, NULL, NULL, FALSE, 0, NULL, folder, &si, &pi)) {
        MessageBoxW(NULL, L"请完整解压软件包，保留程序旁的所有文件夹。", L"梦幻助手", MB_ICONERROR);
        ExitProcess(1);
    }
    CloseHandle(pi.hThread);
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 1;
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hProcess);
    if (code) MessageBoxW(NULL, L"启动失败。请检查 Windows 7 SP1 系统更新和 Visual C++ x64 运行库。", L"梦幻助手", MB_ICONERROR);
    ExitProcess(code);
}
