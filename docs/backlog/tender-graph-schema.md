# Graph schema for tenders (proposal)

**Status:** proposal, on hold (2026-12-25). Nothing here is decided or built. Review it once the data below is complete.
What the graph holds today is in `docs/data-dictionary.md`.

**Scope.** Tenders, buyers, winners and places. News projects, events and sectors are left out until the quality of the
news extraction is checked (PRD milestone 2).

## Wait for

- [x] All award results on display are collected: 1,462 on 2026-12-25.
- [ ] They are read by OCR and extracted with the current prompt version. On 2026-12-25: 1,422 with `award-v9`, 24 pending, 16 without
  readable text.
- [x] The gate (winner, amount and place) is measured again on the full set: 1,066 of 1,191 awards (90%).
- [ ] The open questions at the end of this page are answered from the full set. Questions 1 to 3 are; load from `silver.*`.

## Shape

```
(:Buyer)-[:ISSUED]->(:Tender)-[:LOCATED_IN]->(:Commune)
(:Company)-[:WON]->(:Tender)
(:Tender)-[:PLANNED_AS]->(:Tender)      # a notice -> the planned contract it came from
```

All node types are already in the PRD's fixed list.

| Node | Key | Main properties |
| --- | --- | --- |
| `:Buyer` | Name, normalised | `name`, `name_printed`, `commune_code` when the buyer is a commune, `verified` once seeded |
| `:Tender` | See open question 1 | `stage`, `outcome`, `title`, `reference`, `portal_refs`, `procedure`, `province_code`, `estimate_mad`, `deadline`, `opening_date`, `published_at`; `month_from`, `month_to` and `budget_year` for planned ones |
| `:Company` | `normalized_name`, as today | `name`, `status: candidate` until matched |
| `:Commune` | HCP code, as today | Verified seed; never edited by a loader |

| Relation | Properties |
| --- | --- |
| `ISSUED` | Provenance only |
| `LOCATED_IN` | `how` (from `seed.match`: named in the notice, buyer, portal...), `confidence` |
| `WON` | `lot`, `amount_mad`, `amount_min_mad`, `includes_tax`, `winner_printed`, `group_id`, `confidence` |
| `PLANNED_AS` | `outcome` (`clear` or `likely`), `score`, `how`, `confidence` |

Every relation also carries what the PRD asks of a fact: `fact_id`, `source` (portal reference), `extracted_by` (model and
prompt version, or rule version), `event_date`, `published_at`, `first_seen`, `last_confirmed`.

## Choices to confirm

| Choice | Proposed | Why |
| --- | --- | --- |
| Lots | One `WON` per lot, no Lot node | The PRD fixes the node types |
| Planned, open, awarded | All `:Tender`, told apart by `stage` | One search covers past and future works |
| Failed or cancelled lots | No `WON`; `outcome` on the Tender | Nobody won, but question 27 needs them |
| Works across a province | `province_code` on the Tender, no `LOCATED_IN` | Province is a place level, not a node type; never guess a commune |
| Joint winners | One `WON` per member, same `group_id`, each with the full amount | The split is not published. Totals count each `group_id` once |
| Tender published twice | One Tender, both keys in `portal_refs` | Otherwise its amount counts twice |
| Weak evidence | Loaded with lower `confidence` | Applies to portal-only places and amounts found in one reading |
| Minimum/maximum contracts | Keep both amounts | `amount_mad` is the maximum; totals must say so |
| Totals and rankings | Computed in PostgreSQL | PRD rule; the graph holds links |
| Company spelling variants | Separate candidates until matched | "HTCC" and "HTTC" may be one firm; a wrong merge is harder to undo |

Contact persons on portal pages are never loaded.

## Checked against the benchmark questions

A reading on paper, not a test. Numbers refer to `docs/benchmark/questions.md`.

| Questions | Covered by | Still missing |
| --- | --- | --- |
| 2, 5, 7, 9, 11, 12, 28, 30 | `stage`, dates, place, buyer | Type of works (road, water, school): see open question 4 |
| 1, 3, 4, 6, 10, 17 | `WON`, `LOCATED_IN`; census for question 3 | Neighbouring communes, for "near" |
| 18, 19, 20, 21, 23 | `WON`, `group_id`, `ISSUED` | Company matching; question 23 also needs enough earlier history |
| 14 | `estimate_mad` against `amount_mad` | An estimate for past awards: it is on open notices and some plans only |
| 16 | `opening_date`, `published_at` | - |
| 24, 26 | `PLANNED_AS` | Many buyers have no usable plan; no link does not prove "not published" |
| 25 | Lots on `WON` | A way to group the stadium's tenders: a `:Project`, entered by hand |
| 27 | `outcome` | A link from a failed tender to its relaunch |
| 13 | - | Small-firms field (`small-firms-field.md`) |
| 8, 15, 22, 29 | - | Distances, bidder lists, news matching |

## Open questions

1. **What identifies a Tender?** *Awards (2026-12-25): `silver.tenders.tender_id`. Organisation + buyer + reference is not unique (AO03/2023
   has two winners), so title and winner are compared too. Open: joining an open notice, and planned contracts.* A result has a different `ref_consultation` from its consultation, and one
   `org_acronyme` can cover several buyers. Candidate key: `org_acronyme` + buyer + the buyer's own reference. Check on
   the full set that it is unique, and that it joins an open notice to its result. Planned contracts have no reference
   and would use `org_acronyme` + `plan_id` + `item`, but `item` can change when the plan rules change version.
2. **How many buyer names are variants of one buyer?** *None seen among the 133 award buyers; key is `silver.buyers.buyer_id`.* Decides whether buyers need an alias file before loading.
3. **How are joint winners split into members?** *By `silver/companies.py`: split only when the notice says "groupement" or repeats "Société"; otherwise the name stays whole.* "Groupement GTR & GTIC" is one name today, and "&" can also be part of
   a company's name.
4. **Where does the type of works live?** A `:Sector` node (in the PRD's list, no seed yet) or a property. Most
   questions about planned works need it.
5. **Which planned contracts are loaded?** All 10,074, or only the works in Casablanca-Settat (2,443).
6. **What confidence values?** Set them from the hand checks in `docs/journal/`, not by feel.

## When it is approved

Add a journal entry with the decision, update the data dictionary and `CLAUDE.md` with the loader, and delete this file.
