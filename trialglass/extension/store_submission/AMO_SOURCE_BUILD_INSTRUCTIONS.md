# Mozilla Add-ons (AMO) Reproducible Source Build Instructions (`v2.0.0`)

`trialglass-mv3-v2.0.0.zip` is built deterministically (LF-normalized, fixed ZIP timestamps, fixed `create_system = 3` cross-OS POSIX header, 16px-padded 128x128 CWS icon) from human-readable TypeScript sources (`background.ts`, `content_badge.ts`, `options.ts`) with **zero external npm dependencies** and **zero obfuscation or minification**.

## 1. Prerequisites

- **Operating System:** Linux (Ubuntu 22.04/24.04), macOS, or Windows 10/11
- **Deno:** `v2.9.9` (`https://deno.com/`)
- **Python:** `3.12+` (standard library `zipfile`, `zlib`, `struct` only)

## 2. Exact Build Commands (From Repository Root)

```bash
deno bundle --format iife --config trialglass/web/deno.json --output trialglass/extension/background.js trialglass/extension/background.ts
deno bundle --format iife --config trialglass/web/deno.json --output trialglass/extension/content_badge.js trialglass/extension/content_badge.ts
deno bundle --format iife --config trialglass/web/deno.json --output trialglass/extension/options.js trialglass/extension/options.ts
python3 -m trialglass.extension.package_extension
```
