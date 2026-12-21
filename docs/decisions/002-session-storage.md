# 002. Bounded local session history

Use a private versioned file for at most 32 entries. Reading and replacing a few hundred KiB requires neither an index nor a background service. Revisit SQLite if project queries or history grow beyond this model.

The format includes a magic header, bounded NUL-delimited strings, big-endian integers and a checksum for accidental corruption. A process lock serializes changes. Writers sync a private temporary file and rename it in the same directory. Readers see a complete old or new snapshot. The checksum provides no authentication. Permissions protect ordinary access. The file is unencrypted.

A pause within the same root intentionally replaces the previous snapshot. Refuse to overwrite corrupt or unsafe state. The file is local to one user and device. An absolute path alone cannot authenticate a replacement repository.
