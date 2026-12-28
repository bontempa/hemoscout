# Report a security issue privately

Use [GitHub’s private vulnerability report form](https://github.com/bontempa/hemoscout/security/advisories/new). If the form is unavailable, ask the maintainer to enable private reporting without describing the issue publicly. Don’t post exploit details, keys or logs in a public issue.

Include the affected version, install method, access mode and steps to reproduce with fictional data. Describe the impact. Rotate any exposed credentials immediately.

hemoscout has not had an independent security audit. Keep setup private and use HTTPS for remote access. Treat the settings volume and backups as secrets. Media apps require usable API keys, so their key files aren’t password hashes. The [Blood release notes](https://github.com/anomalyco/blood/releases/tag/v0.0.25) flag the toolchain’s cryptographic code as unaudited. Don’t expose the service directly to the internet.
