/*
 * EchoRewind Pro launcher.
 *
 * A tiny Windows GUI program that starts the bundled Python runtime and runs the app:
 *     EchoRewindPro.exe [args]            ->  python -X utf8 -B -m echorewind [args]
 *     EchoRewindPro.exe --engine-worker a  ->  python -X utf8 -B -m echorewind.core.engine_worker a
 *     EchoRewindProBackground.exe          ->  same as EchoRewindPro.exe --background
 *         (copy of this file used by the Windows start-up task, which cannot pass arguments)
 *
 * python312.dll sits next to this exe together with python312._pth, which puts Python in
 * isolated mode and lists the only folders it may import from (runtime\Lib, app, ...),
 * so environment variables and per-user site-packages can never change what runs.
 */
#define WIN32_LEAN_AND_MEAN
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <shellapi.h>
#include <wchar.h>

typedef int (*py_main_fn)(int, wchar_t **);

static void fail(const wchar_t *what, DWORD code)
{
    wchar_t msg[1024];
    _snwprintf(msg, 1023,
               L"EchoRewind Pro could not start.\n\n%ls (error %lu).\n\n"
               L"Please repair or reinstall the app: Settings > Apps > Installed apps > "
               L"EchoRewind Pro > Advanced options > Repair.",
               what, (unsigned long)code);
    msg[1023] = 0;
    MessageBoxW(NULL, msg, L"EchoRewind Pro", MB_OK | MB_ICONERROR);
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, LPWSTR cmdline, int show)
{
    (void)inst; (void)prev; (void)cmdline; (void)show;
    static wchar_t exe[32768];
    DWORD n = GetModuleFileNameW(NULL, exe, 32768);
    if (n == 0 || n >= 32768) { fail(L"The program location could not be read", GetLastError()); return 1; }

    wchar_t dir[32768];
    wcscpy(dir, exe);
    wchar_t *slash = wcsrchr(dir, L'\\');
    if (!slash) { fail(L"Unexpected program location", 0); return 1; }
    *slash = 0;
    const wchar_t *exe_name = slash + 1;

    /* Restrict DLL search to the app folder and System32 (no current directory, no PATH). */
    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS | LOAD_LIBRARY_SEARCH_USER_DIRS);
    AddDllDirectory(dir);

    wchar_t dll[32768];
    _snwprintf(dll, 32767, L"%ls\\python312.dll", dir);
    dll[32767] = 0;
    HMODULE py = LoadLibraryExW(dll, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    if (!py) { fail(L"The Python runtime (python312.dll) could not be loaded", GetLastError()); return 1; }
    py_main_fn py_main = (py_main_fn)(void *)GetProcAddress(py, "Py_Main");
    if (!py_main) { fail(L"The Python runtime is damaged (Py_Main missing)", GetLastError()); return 1; }

    int argc = 0;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!argv) { fail(L"The command line could not be read", GetLastError()); return 1; }

    int background = (wcsstr(exe_name, L"Background") != NULL) ? 1 : 0;
    int worker = (argc >= 2 && wcscmp(argv[1], L"--engine-worker") == 0) ? 1 : 0;

    /* new argv: exe -X utf8 -B -m <module> [--background] [user args...] */
    if (worker) background = 0;
    int extra = 6 + background;
    wchar_t **args = (wchar_t **)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(wchar_t *) * (size_t)(argc + extra + 1));
    if (!args) { fail(L"Out of memory", 0); return 1; }
    int k = 0;
    args[k++] = exe;
    args[k++] = L"-X";
    args[k++] = L"utf8";
    args[k++] = L"-B";
    args[k++] = L"-m";
    args[k++] = worker ? L"echorewind.core.engine_worker" : L"echorewind";
    if (background) args[k++] = L"--background";
    for (int i = 1 + worker; i < argc; i++) args[k++] = argv[i];
    args[k] = NULL;

    int rc = py_main(k, args);
    LocalFree(argv);
    return rc;
}
