#pragma once

// Android 3.7.1 loads IL2CPP through libunity's symbol lookup. The game
// publishes its core library before the runtime is safe for worker threads.
void unity_start_watch(void *init, void *init_utf16, void *corlib, void *find_class,
                       void (*report)(const char *));
void *unity_start_symbol(const char *name, void *function);
