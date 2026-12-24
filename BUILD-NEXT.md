# Current direction

24 December 2026. This replaces every earlier tranche, which is in [`docs/history/`](docs/history).

- [#101](https://github.com/gellsmore-svg/SCL/pull/101), [#102](https://github.com/gellsmore-svg/SCL/pull/102), [#104](https://github.com/gellsmore-svg/SCL/pull/104) and [#105](https://github.com/gellsmore-svg/SCL/pull/105) are open. #106 is a draft.
- Issues #89, #90 and #68 concern the move to 2.1 and its release checks.
- Several products keep models here with the experimental 2.1.0 metamodel. A model is a working description that changes with what is
  learned. Its approval records say who applied what.

## Who uses this

It is a product in its own right. In the Digital Mind programme it is used by [Abigail](https://github.com/gellsmore-svg/Abigail), which develops understanding,
and it may be used by [Jethro](https://github.com/gellsmore-svg/Jethro), which represents and relates tasks. Several people and assistants work at once, so check the open
pull requests first and do not build something twice. Take up a change when a real use shows the need, and keep it general.

Each consumer names the exact revision it runs: [Abigail's](https://github.com/gellsmore-svg/Abigail/blob/main/src/abigail/data/suppliers.json),
[Jethro's](https://github.com/gellsmore-svg/Jethro/blob/main/suppliers.lock.json). Changing `main` here does not change them.
