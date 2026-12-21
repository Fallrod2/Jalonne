# Development

Build with make. Use make unit for the scripted adapter and make test for all tests. make clean removes the two generated executables. No global installation is needed. Check git status before and after each change.

For a diagnostic build, run make clean followed by make CFLAGS="-O1 -g -Werror -fsanitize=address,undefined -fno-omit-frame-pointer" test. Test on Debian and macOS before releasing. Avoid machine-specific assumptions about Git hash length and file names.
