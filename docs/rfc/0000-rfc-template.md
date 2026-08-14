# RFC-XXXX: Title

- **Status:** Draft | Proposed | Accepted | Implemented | Rejected | Superseded
- **Author:**
- **Date:**
- **Supersedes / Superseded by:** (link if applicable)

## Summary

One paragraph. If someone reads only this, they should know what's being proposed and why.

## Motivation

What problem exists today that this solves? Cite the specific gap — link to the relevant "what's not real" line in `ARCHITECTURE.md` if applicable. An RFC motivated by "production systems have this" without a specific problem it solves for *this* system is a sign the RFC isn't ready to write yet.

## Non-goals

What this RFC deliberately does not cover, and why. This section prevents scope creep during implementation as much as the design section prevents it during review.

## Detailed design

The actual proposal. Enough detail that someone else could implement it without re-deriving the design decisions. Include:
- New components/dependencies introduced, and exactly what they're for
- Data flow changes (update the diagram, don't just describe it in prose)
- API/schema changes, if any — show the before/after
- Failure modes: what happens when this new component is unavailable? Degraded or hard failure?

## Alternatives considered

At least one real alternative, with why it was rejected. "We could also do nothing" counts if that's genuinely the alternative being weighed.

## Sequencing

If the design is large, break it into ordered phases that are each independently mergeable. Reference this breakdown from `ROADMAP.md`.

## Open questions

Things not yet resolved. It's fine for an RFC to ship with open questions as long as they don't block the first phase.

## Rollback

If this needs to be reverted after partial implementation, what does that look like? For anything touching persistence (new tables, new topics), this matters more than it seems like it should at proposal time.
