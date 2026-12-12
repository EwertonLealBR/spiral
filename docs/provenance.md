# Provenance and originality

Spiral is original work. This page states how its code, text and ideas are produced, so that anyone reading, using or
contributing to the project can rely on it.

## What Spiral is built from

- Spiral's own design, recorded in the architecture decision records under `docs/adr/`.
- General engineering knowledge and publicly documented behaviour of the kinds of tools Spiral works alongside.
- Code written for this repository by its maintainers and contributors, including autonomous agents working from
  issues.

Requirements are written in our own words, as descriptions of behaviour and acceptance criteria. An idea or a
behaviour is not copied code: a capability can be specified and built independently of how anyone else wrote it.

## Rules for contributors, human and agent

1. Do not copy code, tests, comments, documentation text or assets from another project into this repository unless
   its licence allows it and you keep the licence and attribution it requires. Record any such material, with its
   source and licence, in a `THIRD_PARTY.md` file at the repository root in the same change.
2. Do not paste another project's source into an issue, a pull request or a commit message. Describe the behaviour
   instead.
3. Write issues, comments and documentation in your own words. Do not reuse long passages from elsewhere.
4. Agents implement from the issue text and this repository's code only. If you cannot specify a change without
   reading another project's source to reproduce it, stop and ask a maintainer.
5. Do not record other people's personal data (names, handles, contact details) in issues, code or history.

## Licensing

See the licence files at the repository root for the terms that apply to Spiral's own code. Copyright in
contributions stays with their authors under those terms.

## Reporting a concern

If you believe material in this repository was copied without permission, open an issue titled "Provenance
concern" or contact the maintainers. We will review it and remove or relicense the material, or add the missing
attribution, as the licence requires.
