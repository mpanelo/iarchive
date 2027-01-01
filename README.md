# iarchive

[![Checks](https://github.com/mpanelo/iarchive/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/mpanelo/iarchive/actions/workflows/ci.yml)
[MIT license](LICENSE)

Archive an iCloud Photos album to two physical drives on Windows, or verify
and review photos already on disk on Windows and macOS.

> [!WARNING]
> **Active development.** The Windows album downloader is experimental.
> Start with disposable photos. Verified copies cover the files downloaded,
> not your entire library or pending iPhone uploads.

## Get started

- [Archive an iCloud album](docs/workflows.md#archive-an-icloud-album-on-windows) with the Windows helper. Nothing is removed from iCloud.
- [Use existing files](docs/workflows.md#use-existing-files) to inventory, copy and verify an archive.
- [Try the demo](docs/workflows.md#try-the-demo) with generated photos and no Apple sign-in.

## Features

- File inventory, SHA-256 hashes and exact duplicates.
- HEIC/JPEG/PNG previews, similar-image groups and dark-photo candidates.
- A local gallery with keep, flag and defer decisions.
- Resumable scans and JSONL inventory exports.
- Raw copying without overwriting conflicts, deep verification and recovery bundles.

Inventory and review leave files unchanged. Confirmed quarantine moves files
on the primary drive only and supports restore. The local CLI has no cloud
access. Image analysis runs locally without uploads or telemetry.

## Documentation

- [Workflow](docs/workflows.md) and [CLI reference](docs/CLI.md)
- [Windows setup and tests](docs/windows-testing.md)
- [Replication and recovery](docs/replication.md)
- [Safety](docs/safety.md)

## Contributing

[Open an issue](https://github.com/mpanelo/iarchive/issues) with steps to reproduce,
your operating system and the error. Use synthetic examples and remove private
paths or account details from logs.

Read [AGENTS.md](AGENTS.md) and the [development guide](docs/development.md).
See [architecture](docs/architecture.md) for implementation details.

## License

[MIT](LICENSE).
