# How complaint comments are sorted

Comments are written in Portuguese and are **not translated**. Each is lower-cased, accents and punctuation are removed, and word rules ([complaint_themes.py](../python/features/complaint_themes.py)) assign themes. A comment can have several.

The phrases below were written to illustrate the rules. They are not customers' comments.

| Theme | Example phrase | In English | Share of written 1-2 star reviews |
|---|---|---|---|
| Not received | não recebi | I did not receive it | 25.3% |
| Missing part | veio somente um | only one came | 17.9% |
| Wrong or not as shown | produto errado | wrong product | 13.7% |
| Damaged or poor quality | chegou quebrado | it arrived broken | 11.5% |
| No help or refund | quero meu estorno | I want my refund | 10.0% |
| Slow or late | muita demora | a long delay | 7.8% |
| None of the six (see below) | | | 28.3% |

## Reading the shares

They are out of **9,234 written 1-2 star reviews** on delivered orders. They add to more than 100% because one comment can name several problems:

| Comments with | Share |
|---|---|
| One theme | 58.4% |
| Two or more themes | 13.3% |
| None of the six | 28.3% |
| **All comments** | **100%** |

## What "none of the six" means

The word rules found no match. **It does not mean the buyer had no complaint.** In a read of 40 of these comments, they were a mix of:

- a general verdict with no stated problem ("Não recomendo": I don't recommend it);
- a problem outside the six themes, such as costly shipping, having to collect the parcel at the post office, or a missing receipt;
- a problem that does belong to a theme but was worded in a way the rules miss, such as a typo or an unusual phrasing.

Because of the last group, every theme share is an undercount.

Shares are for delivered orders and are undercounts: on 100 comments labelled by the AI assistant the rules were right 80-100% of the time but caught only 60-84% of mentions.
