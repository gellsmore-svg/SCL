# Read-only context for a cognitive consumer

Use `read_domain_context.py` to read records and questions granted by the host
at one exact SCL model revision. Record and question grants are independent.
The caller can supply a realisation identity if the model has one. The
host supplies the grants and decides which actor can invoke the adapter.

The adapter reads through SCL and returns only the fields in its projection.
It refuses stale revisions and incomplete contexts. The returned revision is
the provenance of the snapshot. A host requiring record-level provenance can
read a specifically granted record through `get_record` at that same model
revision and choose which evidence and provenance fields it can disclose.

This example is runnable against SCL's own model at revision
`ea35d4086e97303e862e32cfa5b1794f2d4f06d00a397bfaa10bf7828de2449c`.

```bash
PYTHONPATH=src/tooling python examples/read_domain_context.py . \
  --revision ea35d4086e97303e862e32cfa5b1794f2d4f06d00a397bfaa10bf7828de2449c \
  --allow-record intent-externalise-context --allow-record requirement-versioned \
  --allow-question OQ-001 intent-externalise-context requirement-versioned
```
