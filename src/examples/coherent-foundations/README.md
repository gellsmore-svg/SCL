# Coherent foundations fixture

Synthetic `iomr-evolved` 2.1.0 project. It is a fixture for the experimental
candidate, not an approved model and not a release.

Research and book are two realisations of `foundation-shared`. Delivery and
verification consume the same foundation at their own pins. Scripture,
narrative and worship are domains. `linkage-irreducible` states one
three-domain proposition. `classification.json` holds two label schemes,
`editorial.audience` and `research.priority`. Labels are not authorisation.

The SCL repository allows one file named `open-questions*.md`. This folder
therefore has no `meta/open-questions.md`. Copy the folder out of the
repository and add this header before `validate_model`:

```markdown
# Open questions

This is the only independent list. Refer to a question by its ID.
```

```sh
./imk --root /path/to/copy api validate_model
./imk --root /path/to/copy api validate_scopes --json '{}'
./imk --root /path/to/copy api analyse_impact --json '{"record_id":"requirement-shared-meaning","change_kind":"contract"}'
./imk --root /path/to/copy api analyse_impact --json '{"record_id":"foundation-shared","change_kind":"revision"}'
./imk --root /path/to/copy api get_classification
```

The same operations are MCP tools named `scl_validate_model`,
`scl_validate_scopes`, `scl_analyse_impact` and `scl_get_classification`.
Read `docs/metamodel-2.1.0.md` for the compatibility boundary. OQ-003 through
OQ-006 remain open in proposal `proposal-556331989d4edf55c5f02df0`.
