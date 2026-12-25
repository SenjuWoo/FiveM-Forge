// The whole CfxLua VM and standard library as one translation unit.
// windows.h defines `near` and `far`, which the GLM geometry binding uses as names.
#if defined(_WIN32)
#include <windows.h>
#undef near
#undef far
#endif
#include "onelua.c"
