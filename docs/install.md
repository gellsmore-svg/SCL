# Install

The approved consumer release is 0.3.0. That kit uses the Python standard library. Copy `releases/v0.3.0` and follow the validation checklist in that folder.

The living development tree is 0.4.0-rc.1, Python package `0.4.0rc1`. It requires Python 3.11 or later. `pip install -e .` installs the `mldsa` package used to verify an optional ML-DSA signature. From this repository:

```
python3 -m pip install -e '.[mcp,pq]'
python3 validate-framework.py
./imk validate --strict
python3 -m unittest discover -s tests -v
```

The `mcp` extra runs the MCP contract tests. The `pq` extra (`cryptography` 48 or later) lets the signature tests create ML-DSA signatures. Ordinary `approve_change` records a reviewer identity and does not need either extra.

Regenerate derived documents with `./imk regenerate`.

A consuming project copies `src/examples/project-manifest.json` and points `modelLocation` at its own model. A copied 0.3.0 release can run `python3 iomr-kit/src/framework/consume.py` on that manifest and on `src/examples/consumer-model.json`.

`./imk export cairn` renders the model as a named process. `./imk cairn check` and `./imk cairn propose` parse with the vendored process-description core in `src/tooling/cairn_core` (core 1.0.0). They do not import the Deborah package. A copied 0.3.0 release kit still expects Deborah beside the framework for those two commands.

Integration requires `approve_change` with a reviewer identity, the current revision, and a valid candidate. A detached ML-DSA signature is optional. Set `SCL_ALLOWED_SIGNERS` outside the checkout to require one. The signature is standard base64 of raw ML-DSA over the canonical approval payload, context `scl-iomr-v1`. Use `mldsa65`. File and revision digests remain SHA-256. See [API modelling](api-modelling.md). Canonical model JSON and generated documents may be read directly. Authoring writes go through the service.
