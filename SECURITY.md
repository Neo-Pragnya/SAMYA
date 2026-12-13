# Security policy

## Reporting a vulnerability

Report vulnerabilities privately through
[GitHub security advisories](https://github.com/Neo-Pragnya/SAMYA/security/advisories/new). Please don't open a
public issue. Include the version, a reproduction, the impact and a fix if you have one. We aim to acknowledge
reports within five working days.

Only the latest release on PyPI receives fixes.

## What SAMYA promises

- It reads the JSON documents you pass and returns a result. It opens no network connection, starts no process
  (outside its own command line's argument handling), and writes no file except what the CLI prints.
- It holds no credentials and reads no environment secrets.
- Hostile input cannot make it allocate without bound: exact decimal exponents and text lengths are capped, JSON
  with repeated keys is rejected, and the core forbids unsafe Rust.
- Results are deterministic for the same input and version, and carry SHA-256 digests over canonical JSON.

Each release is checked by `make verify`, `cargo deny`, the distribution scan (`make scan`) and the acceptance gate
against the built wheel.
