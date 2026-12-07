/* Lichal.exe: lançador do pacote Windows (compilado com Zig: zig cc -target x86_64-windows-gnu).
 * Roda python\pythonw.exe app\main.py com a pasta do programa como base, sem abrir janela de console,
 * guarda a saída de erro em lichal.log e avisa se o programa fechou com erro. */
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

static void fail(const wchar_t *msg) {
    MessageBoxW(NULL, msg, L"Lichal", MB_OK | MB_ICONERROR);
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmd, int show) {
    wchar_t exe[MAX_PATH], dir[MAX_PATH], py[MAX_PATH], app[MAX_PATH], script[MAX_PATH], log[MAX_PATH];
    wchar_t line[MAX_PATH * 3 + 16];
    DWORD n = GetModuleFileNameW(NULL, exe, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) { fail(L"Não consegui descobrir onde o Lichal está."); return 1; }
    wcscpy(dir, exe);
    wchar_t *slash = wcsrchr(dir, L'\\');
    if (slash) *slash = 0;

    swprintf(py, MAX_PATH, L"%ls\\python\\pythonw.exe", dir);
    swprintf(app, MAX_PATH, L"%ls\\app", dir);
    swprintf(script, MAX_PATH, L"%ls\\app\\main.py", dir);
    swprintf(log, MAX_PATH, L"%ls\\lichal.log", dir);
    if (GetFileAttributesW(py) == INVALID_FILE_ATTRIBUTES) {
        fail(L"Não achei a pasta python ao lado do Lichal.exe.\nDescompacte o zip inteiro antes de abrir.");
        return 1;
    }
    if (GetFileAttributesW(script) == INVALID_FILE_ATTRIBUTES) {
        fail(L"Não achei app\\main.py ao lado do Lichal.exe.\nDescompacte o zip inteiro antes de abrir.");
        return 1;
    }

    SetEnvironmentVariableW(L"PYTHONUTF8", L"1");
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");
    SetEnvironmentVariableW(L"PYTHONHOME", NULL);
    SetEnvironmentVariableW(L"PYTHONPATH", NULL);

    SECURITY_ATTRIBUTES sa = { sizeof(sa), NULL, TRUE };
    HANDLE hlog = CreateFileW(log, GENERIC_WRITE, FILE_SHARE_READ, &sa, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);

    STARTUPINFOW si;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    if (hlog != INVALID_HANDLE_VALUE) {
        si.dwFlags = STARTF_USESTDHANDLES;
        si.hStdOutput = hlog;
        si.hStdError = hlog;
        si.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
    }
    PROCESS_INFORMATION pi;
    swprintf(line, sizeof(line) / sizeof(line[0]), L"\"%ls\" \"%ls\"", py, script);
    if (!CreateProcessW(py, line, NULL, NULL, TRUE, CREATE_NO_WINDOW, NULL, app, &si, &pi)) {
        fail(L"Não consegui iniciar o Python embutido.");
        return 1;
    }
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 0;
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    if (hlog != INVALID_HANDLE_VALUE) CloseHandle(hlog);
    if (code != 0) {
        wchar_t msg[MAX_PATH + 128];
        swprintf(msg, sizeof(msg) / sizeof(msg[0]),
                 L"O Lichal fechou com erro (código %lu).\nDetalhes em:\n%ls", (unsigned long)code, log);
        fail(msg);
    }
    return (int)code;
}
