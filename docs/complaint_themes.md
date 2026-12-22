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
| Unsorted (no rule matched) | | | 28.3% |

Shares are for delivered orders and are undercounts: on 100 hand-labelled comments the rules were right 80-100% of the time but caught only 60-84% of mentions.
