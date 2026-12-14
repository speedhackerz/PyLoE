# PyLOE Build Spec

The build spec is the normalized input to the PyLOE pipeline. CLI, TUI, and GUI all produce a `BuildSpec`.

## Fields

- `entry`: Python entry file.
- `targets`: list of `os-arch-format` targets.
- `output_dir`: output directory.
- `name`: application/bundle name.
- `onefile`: emit single-file artifact when backend supports it.
- `compression`: `none|zstd|lzma`.
- `obfuscation`: `0` none, `1` bytecode, `2` encrypted deterrence, `3` native opt-in.
- `include_stdlib`: include stdlib modules/data.
- `include_data`: glob patterns relative to entry directory.
- `hidden_imports`: imports analyzer may miss.
- `icon`: icon path and optional Android adaptive background.
- `merge`: owned-binary wrapper config.
- `jobs`: parallel target build workers; `0` = auto (multiplexing).

## Merge guardrail

`merge` requires `i_own_this_binary=true`. This is only for binaries you own or have explicit permission to modify. PyLOE uses wrapper/chaining, not stealth patching.

## Multiplexing

Target builds are multiplexed with `concurrent.futures.ThreadPoolExecutor`. Collection/obfuscation happens once, then each target backend runs in parallel up to `jobs`.
