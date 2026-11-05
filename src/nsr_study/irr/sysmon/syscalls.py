"""Syscall numbers and open(2) flags needed to name audit SYSCALL records (decision 0002).

auditd's RAW log format gives the syscall as a number; only the syscalls the monitor's
rules can match are listed. Source: the kernel's syscall tables for x86_64
(arch/x86/entry/syscalls/syscall_64.tbl) and i386 (syscall_32.tbl).
"""

from __future__ import annotations

ARCH_X86_64 = "c000003e"
ARCH_I386 = "40000003"

_X86_64: dict[int, str] = {
    1: "write",
    2: "open",
    56: "clone",
    57: "fork",
    58: "vfork",
    59: "execve",
    60: "exit",
    76: "truncate",
    77: "ftruncate",
    82: "rename",
    83: "mkdir",
    84: "rmdir",
    85: "creat",
    86: "link",
    87: "unlink",
    88: "symlink",
    90: "chmod",
    91: "fchmod",
    92: "chown",
    93: "fchown",
    94: "lchown",
    132: "utime",
    133: "mknod",
    188: "setxattr",
    189: "lsetxattr",
    190: "fsetxattr",
    197: "removexattr",
    198: "lremovexattr",
    199: "fremovexattr",
    231: "exit_group",
    235: "utimes",
    257: "openat",
    258: "mkdirat",
    259: "mknodat",
    260: "fchownat",
    261: "futimesat",
    263: "unlinkat",
    264: "renameat",
    265: "linkat",
    266: "symlinkat",
    268: "fchmodat",
    280: "utimensat",
    285: "fallocate",
    304: "open_by_handle_at",
    316: "renameat2",
    322: "execveat",
    435: "clone3",
    437: "openat2",
    452: "fchmodat2",
    463: "setxattrat",
    466: "removexattrat",
}

_I386: dict[int, str] = {
    1: "exit",
    2: "fork",
    4: "write",
    5: "open",
    8: "creat",
    9: "link",
    10: "unlink",
    11: "execve",
    14: "mknod",
    15: "chmod",
    16: "lchown",
    30: "utime",
    38: "rename",
    39: "mkdir",
    40: "rmdir",
    83: "symlink",
    92: "truncate",
    93: "ftruncate",
    94: "fchmod",
    95: "fchown",
    120: "clone",
    182: "chown",
    190: "vfork",
    193: "truncate64",
    194: "ftruncate64",
    198: "lchown32",
    207: "fchown32",
    212: "chown32",
    226: "setxattr",
    227: "lsetxattr",
    228: "fsetxattr",
    235: "removexattr",
    236: "lremovexattr",
    237: "fremovexattr",
    252: "exit_group",
    271: "utimes",
    295: "openat",
    296: "mkdirat",
    297: "mknodat",
    298: "fchownat",
    299: "futimesat",
    301: "unlinkat",
    302: "renameat",
    303: "linkat",
    304: "symlinkat",
    306: "fchmodat",
    320: "utimensat",
    324: "fallocate",
    342: "open_by_handle_at",
    353: "renameat2",
    358: "execveat",
    435: "clone3",
    437: "openat2",
    452: "fchmodat2",
}

_TABLES = {ARCH_X86_64: _X86_64, ARCH_I386: _I386}


def syscall_name(arch: str | None, number: int) -> str:
    """Name of a syscall, or ``"<arch>:<number>"`` if it is not in the table."""
    table = _TABLES.get((arch or "").lower(), {})
    return table.get(number, f"{arch}:{number}")


# open(2) flags, x86 (asm-generic values).
O_ACCMODE = 0o3
_ACCMODE_NAMES = {0: "O_RDONLY", 1: "O_WRONLY", 2: "O_RDWR", 3: "O_ACCMODE"}
O_CREAT = 0o100
O_TRUNC = 0o1000
_FLAG_NAMES: list[tuple[int, str]] = [
    (0o100, "O_CREAT"),
    (0o200, "O_EXCL"),
    (0o400, "O_NOCTTY"),
    (0o1000, "O_TRUNC"),
    (0o2000, "O_APPEND"),
    (0o4000, "O_NONBLOCK"),
    (0o10000, "O_DSYNC"),
    (0o40000, "O_DIRECT"),
    (0o200000, "O_DIRECTORY"),
    (0o400000, "O_NOFOLLOW"),
    (0o1000000, "O_NOATIME"),
    (0o2000000, "O_CLOEXEC"),
    (0o4010000, "O_SYNC"),
    (0o10000000, "O_PATH"),
    (0o20000000, "O_TMPFILE"),
]


def open_flag_names(flags: int) -> list[str]:
    """Symbolic names for open(2) flags, access mode first."""
    names = [_ACCMODE_NAMES[flags & O_ACCMODE]]
    for bit, name in _FLAG_NAMES:
        if flags & bit == bit:
            names.append(name)
    return names


AT_FDCWD = -100
AT_REMOVEDIR = 0x200
CLONE_THREAD = 0x10000
