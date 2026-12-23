# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

`Revopay` is a small, dependency-light Python wrapper around the **Revolut Merchant API** (orders + webhooks). The whole implementation is ~350 lines across four files in `revopay/`.

The capitalization split is deliberate, not an oversight to tidy up: the project, GitHub repo and distribution are `Revopay`, while the import package stays lowercase `revopay/` per PEP 8. PyPI normalizes distribution names case-insensitively (PEP 503), so both spellings resolve to the same project there.

## Commands

```bash
pip install -e '.[dev]'    # editable install with pytest
python -m pytest -q        # whole suite
python -m pytest tests/test_webhook_signature.py -q          # one file
python -m pytest -q -k rotation                              # one test by name
python -m build --outdir builds/dist                         # or: python setup.py sdist bdist_wheel
```

Generated files belong in `builds/`, never in the project root. `setup.cfg` redirects `build_base`, `egg_base`, both `dist_dir` settings and the pytest cache there; `python -m build` ignores `dist_dir` and needs `--outdir` passed explicitly. Bytecode caches are the one thing a config file cannot move — that takes `PYTHONPYCACHEPREFIX=builds/pycache` in the environment.

`builds/.gitkeep` is tracked on purpose: `egg_base` fails if the directory does not already exist, so it cannot be created lazily.

There is no linter config and no CI.

`python` is not on PATH on this machine (NixOS); nothing is installed globally. Run the suite through nix instead, and do not claim a command ran without it:

```bash
nix-shell -p python3 python3Packages.pytest python3Packages.requests python3Packages.iso4217 \
  --run 'python -m pytest -q'
```

Tests patch `revopay.client.requests.request` through the `recorder` fixture in the root `conftest.py`, which records calls and replays queued `FakeResponse` objects. Every API call funnels through `Client._request`, so that one patch point covers the whole surface; `conftest.py` lives at the repo root so that `import revopay` resolves.

Before trusting a green run, revert the fix under test and confirm the test actually fails — the original defects were all unexecuted-path bugs that a passing suite would not have caught.

## Architecture

Everything lives on one class, `revopay/client.py::Client`, with the resource types as **nested classes** (`Client.Order`, `Client.Webhook`, `Client.Webhook.Events`). This nesting is deliberate — resources are never constructed by users directly; they come back from `Client` factory methods and hold a back-reference to the client that made them, so `order.cancel()` / `webhook.delete()` reuse the parent's auth headers.

Key points when extending:

- **All HTTP goes through `Client._request(method, path, headers, json)`.** It raises `RevolutAPIException` on status >= 400 and a bare `Exception` on undecodable JSON. An empty response body is tolerated and returns `{}` — `DELETE /api/1.0/webhooks/{id}` answers `204 No Content`. Never call `requests` directly from a new method.
- **Three header sets are built in `__init__`**: `POST_HEADERS` (full, with `Content-Type`), `GET_HEADERS` (copy without `Content-Type`), `DELETE_HEADERS` (auth only). Pass the matching one explicitly — `_request` has no default.
- **Two API path families coexist**: orders use `/api/orders`, webhooks and `retrieve_orders` use `/api/1.0/...`. Both are current Revolut paths — don't "normalize" them.
- **Amounts are converted to minor units** by `Client._to_minor_units` using `iso4217.Currency.exponent`. Public methods take major units (`Decimal`/`int`) plus an `iso4217.Currency`; the API only ever sees integers-as-strings. The conversion goes through `Decimal(str(amount))` and rounds `ROUND_HALF_UP` — do not reintroduce float arithmetic or `int()` truncation here, both silently lose a minor unit (`int(100 * 1.15) == 114`; 4586 of the first 100000 cent amounts truncate this way).
- **`REVOLUT_API_VERSION`** (`client.py`) is sent as the `Revolut-Api-Version` header on every request and is the single place to bump the pinned API date.
- Sandbox vs production is a single `sandbox: bool` on the `Client` constructor, selecting between the two module-level URL constants.

## Webhook signature verification

`revopay/utils.py` is standalone (no client instance needed) and implements Revolut's documented scheme. Do not "simplify" any of this — each piece is load-bearing:

- The signed payload is `v1.{Revolut-Request-Timestamp}.{raw-body}`, not the body alone.
- `Revolut-Request-Timestamp` is a UNIX timestamp in **milliseconds**; `is_valid_webhook` rejects anything outside ±5 minutes to block replay of an intercepted payload (`tolerance_ms=None` disables the check).
- The expected `Revolut-Signature` is `v1=` + HMAC-SHA256 hex digest, keyed with `Webhook.signing_secret`.
- The header may carry several comma-separated signatures while a secret is being rotated — any match is accepted.
- Comparison uses `hmac.compare_digest` on **encoded bytes**; it raises `TypeError` on non-ASCII `str` input, and the header is attacker-controlled.
- Callers must pass the raw body bytes. A JSON parse/re-serialize round trip changes the bytes and invalidates the signature; the README example notes this for Flask (`request.get_data()`, not `request.json`).

Ref: https://developer.revolut.com/docs/guides/merchant/monitor-and-observe/webhooks/verify-the-payload-signature
