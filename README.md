# Runner Trusted Too Much

**Category:** web / CI · **Difficulty:** Medium · **Points:** 200 · **Port:** 8099

Nightfall's self-hosted CI runner lets engineers queue "review runs" — single
git commands executed inside a clone of the docs repo. The runner executes
without a shell, rejects shell metacharacters, and allowlists only
`status`, `log`, and `difftool`.

## Service

```text
POST /submit   cmd=<git command>
GET  /runs/<key>
GET  /health  (not present; use /)
```

There is no run listing and no redirect to a run id. A review window is keyed
by:

```text
first 12 hex characters of SHA-256 of the exact command line
```

The submit page explains the key rule; you derive the key and fetch
`/runs/<key>`.

## Source

`app/main.py` is the runner console and policy. The argument-injection path is
part of the challenge; the source is provided as the handout.

## Local test flag

```text
AdwaCTF{local_test_flag}
```

That is not the event flag. The Adwa platform injects a unique
`AdwaCTF{runner_trusted_too_much_<16-hex-hmac>}` value per player.

## Local run

```sh
docker compose up -d
# http://localhost:8099
```

## Flag

Submit the dynamic flag returned by the review window when the challenge is
solved.
