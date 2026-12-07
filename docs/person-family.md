# The Person family tab

A person's family is part of their own dossier: the spouse, the children, the
grandchildren, the siblings, the parents, and now the **marriages**. This page
records the contract that `siraj_research/utils/family.py`,
`utils/marriage.py` and the `Person` controller implement.

## Two levels, on purpose

| question | where it is answered | why |
| --- | --- | --- |
| "What is this person's marital status?" | `marital_status` — one Select | the question every list and report asks |
| "Who are they married to, since when, and how did it end?" | `marriages` — one row per union | a person may have several spouses, at once or in sequence |
| "Who is the spouse *now*?" | `current_spouse` — read-only Link | the answer a dossier is usually read for |
| "What did the source actually say about the primary spouse?" | the flat `spouse_name` / `marriage_date` / `marriage_place` block | a source often names one spouse in one sentence |

The three options of `marital_status` are **Married**, **Single** and
**Divorced**, plus the blank that means "not recorded". A divorce no longer
hides the Spouse and Children sections — the family a marriage produced does not
disappear with the marriage.

## A marriage is a row

`Person Marriage` is a child table. Each row carries:

| field | meaning |
| --- | --- |
| `person` | the spouse's own `Person` record, **if they have one** |
| `spouse_name` | the spouse as the source names them, if they do not |
| `status` | Married, Divorced, Widowed, Separated — per union, not per person |
| `is_current` | derived: marked Married and no end date |
| `marriage_date`, `marriage_date_as_stated` | the comparable date and the wording the source used |
| `end_date`, `end_date_as_stated` | divorce, separation, or the spouse's death |
| `marriage_place` | a `Place` record, when known |
| `notes` | anything the source adds |

**A row never requires a `Person` link.** A dossier must be able to describe a
wife who is not — and may never become — a record of her own. That is the same
rule the siblings table already follows: the link is a convenience, the row is
the truth.

## When the section appears

The Marriages section follows the Spouse and Children sections: it is hidden for
a person recorded as **Single**, because there is no marriage to describe. Two
details are deliberate.

* **The rows keep it visible.** The condition is
  `marital_status != 'Single' || marriages.length` — a status change never hides
  a union that has already been recorded. Values behind a hidden section are
  kept anyway (Frappe submits what is in the document), but a table the
  researcher cannot see is a table they cannot check.
* **A blank status shows it.** Spouse and Children hide when the status is
  blank; the marriages table does not, because a widowed or separated person's
  union is *recorded here* and the three-option field cannot say "Widowed". A
  blank means "not recorded yet", and this is where it gets recorded.

## What is derived

* `is_current` — `status == "Married"` **and** no `end_date`. Neither half alone
  is enough: a divorce often has no recorded date, and a date alone does not say
  how a union ended.
* `marital_status` — while there are rows: **Married** if any union is ongoing,
  **Divorced** if every union ended in divorce, and otherwise **left as typed**.
  Widowed and Separated are union facts the three-option field cannot express,
  so it is not flattened into a wrong answer. With no rows, the field is exactly
  what the researcher typed — legacy records keep working.
* `current_spouse` — the other partner of the newest ongoing union, if that
  union links a `Person`.
* `family_summary` — gains `Marriages: 2 · Current spouse: …` when rows exist.

## One union, both dossiers

When a row links a `Person`, saving the parent writes the reciprocal row on the
spouse's record: same status, same dates, same place, same notes, with
`person` pointing back. The reciprocal row is matched on
`(person, marriage_date)`; an undated pair is matched only when there is exactly
one candidate, and an ambiguous record gets a new row rather than a silent
rewrite.

Removing the row removes its mirror. Recursion stops with
`frappe.flags.siraj_marriage_sync`: the spouse's own save does not mirror back.
A spouse this user may not write to is reported in an orange message, never
written behind Frappe's permission check.

## Existing dossiers

The flat `spouse_name` block is **kept**, never cleared, so no data moved when
the table arrived. To give an old dossier its first row:

```
bench --site site1.local siraj-research marriages-backfill
bench --site site1.local siraj-research marriages-backfill --apply
bench --site site1.local siraj-research marriages-backfill --limit 500 --apply
```

Only what the flat fields prove is converted: `Married` becomes an open union,
`Divorced` a divorced union. `Single`, Widowed and blank are reported as
`skipped_ambiguous` — those fields do not say that a union existed, and
inventing one would be worse than leaving the legacy field alone. A record that
already has rows is counted as `already_has_rows` and left untouched.

The report states the archive size, so `examined: 0` is never a mystery:
`persons_total` is every Person record, `examined` is how many have a spouse
name, and `skipped_no_name` counts records whose flat fields prove a union
(`Married`/`Divorced` with a date or a place) but never name the spouse — those
are reported, not converted, because a row without a spouse could not be saved.
When nothing is examined the report carries a `hint` saying so.

## What was deliberately not built

A shared `Marriage` DocType (one document per couple, both partners linked) is
the other obvious design. It was rejected because it makes the `Person` record
dependent on the existence of a second record: the majority of spouses in this
archive are named in a source and have no dossier of their own, and a marriage
that cannot be recorded is a marriage that gets written into a note instead.
Embedded rows keep every dossier complete on its own; the reciprocal row adds
the two-sided view when both sides exist.
