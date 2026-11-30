# Security policy

## Supported versions

Security fixes are provided for the latest release.

## Reporting a vulnerability

Please do not report security issues in public GitHub issues. Use GitHub's
private vulnerability reporting feature for this repository. Include steps to
reproduce the issue and its potential impact.

## Security properties

Fogmap rearranges text; it does not anonymize or securely redact it. The
RestoreMap contains the complete original text in plaintext unless encryption
is enabled. Anyone with an unencrypted RestoreMap can reconstruct the source.

Encrypted RestoreMaps use Scrypt and AES-256-GCM. Protect passphrases, prefer a
key file over an inline command-line key, and keep a separate backup of the
RestoreMap. Encryption cannot recover a lost passphrase or map.
