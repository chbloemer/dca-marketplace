"""The factory's one boundary to the platform and the environment (WP-243 #21): every file read or written, every path
that becomes a name, every process started, every tool looked up, every repository located goes through it, and no
module of the package reaches the platform beside it (`architecture.platform_findings`).

    files       UTF-8 text with `\\n` line ends read and written; bytes; the litter an OS or an interpreter drops
    paths       a native path as the project names it — `/` between folders, relative to a root; output folder names
    processes   one launcher with an explicit environment and signal disposition; one tool lookup; the process tree
"""
