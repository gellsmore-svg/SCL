# Read-only context for a cognitive consumer

Use `read_domain_context.py` to read a bounded projection of records and questions
granted by the host at one exact SCL model revision. Supply the expected revision and
the approved record IDs. Question grants are separate. A caller can also supply the
actual realisation identity when the model has one. The host owns the grants and installs
the example as a local process. Model-generated arguments alone confer no authority.

The service resolves records. The adapter only returns the approved projection and
refuses stale or incomplete context. Running the adapter requires no approval operation.

The current SCL main suite ran 292 tests with three skips after installing the optional
cryptography library into a temporary dependency directory. At the exact PR heads,
the four large-proposal end-to-end tests passed on `336567b3` (PR #99) and the nine
migration tests passed on `32cfec82` (PR #91). These runs exercise the existing service and
review paths. The generic customised trust-root transition needed by RS remains a
separate change requiring a reviewed protocol and genuine approval.
