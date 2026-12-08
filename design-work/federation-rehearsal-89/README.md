# Federation rehearsal on the real family shape (#89 C)

**Noncanonical.** Each real product proposal (Abigail #1, Tirzah #88,
Ellensúly #9, Mahalath #29, Deborah #23) and SCL's own model, migrated to
2.1.0 through `migrate_metamodel`, were committed **only in isolated scratch
copies** under the reviewer `rehearsal-not-approval`. Nothing was pushed or
written to a product repository. No model here is committed or approved.

The `contributes_to` links are **structural fixture links**: each supplier's
first root intent to Abigail's first root intent, chosen mechanically. They
are **not contribution claims**. Abigail's contribution matrix is Abigail's
decision (Abigail #3). Keturah, Milcah and Hoglah ids are placeholders for a
provider missing from disk, one unreadable, and one outside the catalogue.

Run: `python -I federation_rehearsal.py <scl> <consumer-exports> <scl-2.1-copy> <work> <out.json>`
(consumer exports from `design-work/consumer-proving-89/prove_consumers.py`). Raw: `report.json`.

## Before any link: no federation exists yet
None of the five proposals contains a cross-model link, and Abigail has no
`federation.json`. The family is five independent models until Abigail #3
stages consumer-owned links against approved supplier models.

## What the machinery did with the real models
- **Collective view from Abigail, now:** 28 nodes, 29 edges, 0.07 s.
  15 resolved; Ellensúly's linked intent reported `retired` and not followed;
  placeholders `missing`, `denied` and `not-authorised`; `complete: false`.
- **At an earlier date, before the retirement:** 33 nodes, with Ellensúly's
  refining intents resolved through its own history.
- **Cycle** (Tirzah's copy links Abigail back): detected through both paths
  of the diamond; the traversal terminates.
- **Suppliers unchanged:** a byte digest of every supplier tree is identical
  before and after all reads.
- **Abigail's own coverage:** all 9 intents ready after the scratch commit.
  Contributions do not count as local coverage.

## Framework gap found and fixed
`review_contributions` reported Tirzah as `unknown` ("dependency scope not
available at both times") although every provider was readable and Tirzah's
scope had changed. Cause: through the cycle, the review graph re-entered
Abigail and reached Ellensúly's retired intent via an edge Abigail owns. The
review treated any non-resolved node as incomplete, and counted nodes reached
through consumer-owned edges even though it already excluded those edges.
One supplier's retirement therefore hid another supplier's change.

Fix: a supplier's scope is what its Intent reaches without crossing
consumer-owned edges. Only unreadable records (missing, denied, unavailable,
not-authorised, wrong identity, absent) or truncation make it `unknown`.
After the fix: Tirzah `affected`, Ellensúly `retired`, Mahalath, Deborah and
SCL `unaffected`, placeholders `unknown`. Regression test:
`test_another_suppliers_retirement_does_not_blind_a_cyclic_supplier_review`.
