#include <stdio.h>

/*
 * PyLOE native bootstrap stub (scaffold).
 * Production stub responsibilities:
 *  - locate appended PLOE container
 *  - decompress manifest/payload
 *  - extract to temp/cache
 *  - exec bundled python with bootstrap.py
 *  - support merge chain mode
 */
int main(int argc, char **argv) {
    (void)argc; (void)argv;
    fprintf(stderr, "PyLOE native stub scaffold. Use generated platform launcher or build a full stub.\n");
    return 127;
}
