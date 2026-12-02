# The checks and why

| check | fails when | why |
|---|---|---|
| layers | the front matter's `layers` have no `layers_from`, it quotes text in neither the spec nor the PRD (a spec line marked as a proposal does not count), or a declared layer is not named in the quote | every vertical check runs against these layers, so the agent must not choose them unseen: an eval run once collapsed four named adapters into "adapters" |
| vertical | a `slice` touches one layer | feedback arrives only when the last layer exists; a thin slice through every layer gets it early |
| skeleton | increment 1 has no Must through every declared layer | the first increment proves the architecture end to end before anything is deepened |
| trace | a Must cites nothing or `Proposed:`; cites a turn that is not the settled goal, success check or anti-goal in a verified readiness.json; or quotes fewer than four words, or words not in the PRD's goal, success check or anti-goal | a Must is a Must because the PRD's goal, success check or anti-goal needs it |
| scope | a Should or Could traces to nothing, to a turn that is not the person's, or to words in neither the PRD nor the spec, and is not `Proposed:` | no invented scope: the person sees every addition and confirms it |
| mix | an increment's Must effort is over 60%, not counting unconfirmed `Proposed:` slices | DSDM's guidance for confidence in the Musts (see dsdm.md) |
| contingency | an increment has no Could that the PRD, spec or person asked for (a `Proposed:` Could does not count) | the Coulds are what gets dropped when the timebox runs short; dropping an invented one protects nothing (found by eval T4, where a proposed export kept an increment at 57%) |
| acceptance | no criteria, or a criterion that names nothing it proves | the trace runs PRD → slice → test |
| specifics | a criterion adds a figure ("five-minute", "95%") or a capitalised name ("TextEdit") the PRD and spec do not contain, and does not start `Proposed:` | a testable criterion often needs a number nobody chose; marking it makes it the person's choice, not a silent invention. New scope in plain lowercase words ("starts at login") has no surface form a script can see, so the person's review still matters |
| blocks | an unknown blocker, or a cycle | a cycle means nothing can start |
| size | an `L` with no note | a slice is one context window, one pull request, and demoable on its own |

`check` also prints `split?` advice, which never changes the exit code: every L Must, and the heaviest
Must of an increment over 60%. Take each to the person as a question (which parts are essential, which
could wait), in the spirit of story decomposition: from the goal down to the smallest parts that still
deliver something, each traced back to the goal (Agile Extension to the BABOK Guide, s. 7.18).

Order is fixed before the share is fitted. Every Must goes in the earliest increment its blockers
allow, goal-named Musts first, and is never moved later to make room. A Should or Could joins an
increment only once every Must unblocked by then is there, and never ahead of the Must it is a
workaround for: swap in week 1 with drop-out in week 2 meets 60% on paper and delays what matters
(eval T4, 2026-11-12), and a timing Could in week 1 with the goal's long-email Must in week 2 did the
same (evals T1-T3, 2026-12-02). Within that order, the next traced Shoulds and Coulds count toward the
share: they are contingency, not padding. Spread them so each increment keeps one to drop. Before
saying the share cannot fit, merge the first path into one skeleton Must through every layer and pull
traced Shoulds and Coulds forward within the order; `check` prints them as `fit?` advice, which never
changes the exit code. Then state each increment's total and ask whether it fits the timebox. No
script can see value order or capacity; the agent asks.

When `mix` or `contingency` fails, an override is the last move, not the first. First split the
heaviest Must into its parts and give the parts their own priority: often only part of it is a Must.
If every part is still a Must, the denominator is the lever: pull in the `fit?` slices.
If the scope still cannot flex, propose a contingency increment at the end, planned with nothing in it,
and plan to the date before it; the person then decides whether to accept the mix, and that decision is
recorded with `accept` like any other. (DSDM handbook, ch. 17.2, statement 5; see dsdm.md.)

Horizontal work that has to be horizontal (a prefactor that makes the next slice easy, or a wide
change done as expand, migrate, contract) is labelled with its `kind` and exempt from `vertical`.

An override is the person's decision, never the agent's. `check_tickets.py accept` records it only
when it matches a current finding, with the turn and quote of the person's own words. When a session
transcript can be read (through spec-ready), the quote is checked against that turn when it is
recorded and again on every `check`; an entry missing its turn, quote or mode is not applied. When no
transcript can be read, the override is recorded as attested: `check` then exits 2 and lists it, so
the person sees that their words were not checked. A hand-edited override is still possible; `check`
shows every override it applies, which is what makes one visible.
