# Variation quests and event summons

Fresh builds and Everything Open use the last run of each of the 32 chapters in both regions. They retain 35 summon sets, 66 ticket tiers and 417 levels, including the extra crossover volumes. Aurora Dynast uses set 329, Witch uses 331, and Puppets uses 324.

Custom lists each run separately. Selecting the first Aurora, Witch or Puppets opens sets 300, 301 or 317 and 319 respectively. Both runs of one chapter can be open together. Each checkbox controls the quests, ticket drops and all summon tiers for that run. The Archive timeline shows all 35 regional runs in UTC regardless of which ones are playable. Each entry links to its own quest list, summon windows and tickets.

The [regional schedule](../app/variation_schedule.csv) lists the 35 runs of 32 quests in each region. Each row describes one summon tier. The 39 sets have 74 tiers, 68 distinct tickets and 461 levels per region. Global uses the game's fixed PST offset (UTC−8). Japan uses JST (UTC+9). Dates in the picker are historical. Open All preserves the opening dates and extends expiry so the selected quests and boxes remain playable. Calendar moves the quest, ticket and summon windows together.

The `Master` column identifies the live regional master used for each run. The quest chapter gives the banner and quest window. Follow its sequence groups, quests, pickup groups and battle rewards to get the actual drops. The display group identifies the preview ticket. The quest link identifies the first summon. The acquisition routes identify the art and window of each summon level. Ticket terms supply an independent check. The first two JP events predate the ticket terms and use the level routes for expiry.

## Corrected shortcuts

The old link field disagreed with the quest drops and the reward preview in **both** regions. The corrected shortcut shows the first ticket the quest actually awards. The other tiers keep their own tickets. On-screen names and tier icons can be compared in the videos below. Numeric IDs come from the game tables.

| Quest | Former ticket | Correct ticket | All tickets in tier order | First summon |
| --- | ---: | ---: | --- | ---: |
| Blazing Daemon | 6012 | 6013 | 6013, 6014 | 312001 |
| Tempestuous Resentful Witch | 6013 | 6015 | 6015, 6016 | 313001 |
| Blazing Blossom | 6014 | 6017 | 6017, 6018, 6019 | 314001 |
| Blazing Dynast | 6032 | 6033 | 6033, 6034, 6035 | 321001 |

## First runs and reruns

| Quest | First banner and tickets | Rerun banner and tickets | Global evidence |
| --- | --- | --- | --- |
| Aurora Dynast | 300 · 1007 | 329 · 6055–6057 | [July 2023 rerun notice](https://www.reddit.com/r/NieRReincarnation/comments/1586zmn) |
| Blazing Resentful Witch | 301 · 6001 | 331 · 6061–6063 | [August 2023 rerun notice](https://www.reddit.com/r/NieRReincarnation/comments/160xxph) |
| Puppets Parrah-Noya | 317 · 6029–6031 | 324 · 6042–6044 | [Quest poster at 0:05](https://www.youtube.com/watch?v=CTHOfMfWI6E&t=5s), [first notice](https://www.reddit.com/r/NieRReincarnation/comments/ys5fdn), [second volume](https://www.reddit.com/r/NieRReincarnation/comments/yyfh3s), [rerun](https://www.reddit.com/r/NieRReincarnation/comments/13bmhtn) |

Aurora's original seven levels use `event_300` through `event_306`. Puppets 324 deliberately reuses the original `event_317_*` **summon** artwork. The quest poster, summon IDs, progress and ticket IDs are separate. The first Puppets run added volume 319 after seven days. Both original volumes spend the same three colors.

The [Nelgel crossover](https://nierrein.guide/event/variation-nelgel-the-netherfiend) added sets 334 and 335 after seven and fourteen days. Both spend ticket 6066, as does 333. Tempestuous Armed Aberration added 338 after fourteen days and shares ticket 6068 with 337. Archived Global notices 822, 1391, 1397 and 1511 give the additional openings on Nov 17, 2022, Oct 12 and 19, 2023, and Dec 21, 2023 respectively. They are in `notices.json` in `inputs/bunker-notices-pinned.zip`.

## When the sources disagree

- **Global 302.** The [quest notice at 7:24](https://www.youtube.com/watch?v=4Nc1kx-3zmk&t=444s) shows Aug 25 through Sep 5, 2021 PST. The [summon screen at 17:31](https://www.youtube.com/watch?v=4Nc1kx-3zmk&t=1051s) shows a single ticket and a Sep 7 deadline in the player's local time. Master `20210905215427` agrees. A later ticket-only change in `20210907173234` gives Sep 8. The draw routes still end Sep 7. The patch uses the recorded draw cutoff for both.
- **Global 304, 305, 306 and 308.** Some routes revert to JP dates months earlier than the Global quests. The Global ticket terms match the earlier Global route snapshots `20211017175143`, `20211118172112`, `20211220020418` and `20220203173735` respectively. In particular, ticket 6006 remains usable through Jan 4, 2022.
- **JP 302 and 309.** The recordings below show the launch deadlines. In master `20210528162812`, 302 moved from May 31 to Jun 1, 2021 and ticket 6002 from Jun 2 to Jun 3. The acquisition route retained Jun 2. The patch follows the extended ticket term. For 309, `20220119214444` extended the quest to Jan 22, 2022 and the ticket to Jan 24. Master `20220121104500` also updated the draw route.
- **JP 312.** The [Japanese draw screen at 0:02](https://www.youtube.com/watch?v=xgPm-Dnmvk8&t=2s) shows Apr 22, 2022 at 06:59 JST. Master `20220418105918` ends the quest Apr 20 at 10:59 and both tickets and draw routes 44 hours later. Global retains its own 48-hour interval.

## Japanese footage, 2021–2022

The Event tab shows the summon title, art, draw period and draw button. The last column gives the first tier's visible **cost per draw**, separate from the number of ticket types. The 302 and 309 dates shown here are the earlier advertised dates. See the extensions above.

| Set | Summon screen | On-screen dates, JST | Cost |
| ---: | --- | --- | ---: |
| 300 | [Aurora Dynast](https://www.youtube.com/watch?v=p9BDc-qwoK4&t=2s) | Mar 13 – Apr 2, 2021 | 1 |
| 301 | [Blazing Resentful Witch](https://www.youtube.com/watch?v=nL7ugc7edZw&t=2s) | Apr 20 – May 2, 2021 | 1 |
| 302 | [Tempestuous Senior Officer](https://www.youtube.com/watch?v=0nMBCy33sy8&t=7s) | May 20 – Jun 2, 2021 | 1 |
| 303 | [Cascading Armed Aberration](https://www.youtube.com/watch?v=v7q9cbby_OQ&t=2s) | Jun 22 – Jul 2, 2021 | 1 |
| 304 | [Aurora Daemon](https://www.youtube.com/watch?v=XZoupkJruqk&t=2s) | Jul 21 – Aug 2, 2021 | 1 |
| 305 | [Cascading Blossom](https://www.youtube.com/watch?v=R3NmOxFhXuw&t=2s) | Aug 9 – Aug 20, 2021 | 1 |
| 306 | [Gloomy Resentful Witch](https://www.youtube.com/watch?v=QZZzAvzPwBM&t=2s) | Oct 11 – Oct 27, 2021 | 1 |
| 307 | [Blazing Armed Aberration](https://www.youtube.com/watch?v=-B6paKIusJw&t=2s) | Nov 10 – Nov 21, 2021 | 1 |
| 308 | [Cascading Daemon](https://www.youtube.com/watch?v=C25jmQed-W8&t=2s) | Dec 10 – Dec 22, 2021 | 1 |
| 309 | [Aurora Blossom](https://www.youtube.com/watch?v=eJWdveg5yco&t=2s) | Jan 11 – Jan 23, 2022 | 1 |
| 310 | [Tempestuous Dynast](https://www.youtube.com/watch?v=aTm7RXdWGWU&t=2s) | Feb 10 – Feb 20, 2022 | 1 |
| 311 | [Gloomy Senior Officer](https://www.youtube.com/watch?v=jfF5WFn5cq8&t=2s) | Feb 28 – Mar 12, 2022 | 1 |
| 312 | [Blazing Daemon](https://www.youtube.com/watch?v=xgPm-Dnmvk8&t=2s) | Apr 11 – Apr 22, 2022 | 5 |
| 313 | [Tempestuous Resentful Witch](https://www.youtube.com/watch?v=D1zVlt9NCu4&t=2s) | Apr 30 – May 12, 2022 | 5 |
| 314 | [Blazing Blossom](https://www.youtube.com/watch?v=TME735a-ros&t=2s) | Jun 10 – Jun 22, 2022 | 5 |
| 315 | [Gloomy Armed Aberration](https://www.youtube.com/watch?v=Xz8Gt0P28EQ&t=2s) | Jul 11 – Jul 23, 2022 | 5 |
| 316 | [Cascading Mage](https://www.youtube.com/watch?v=qznuYK6t68A&t=2s) | Aug 31 – Sep 14, 2022 | 5 |
| 317 | [Puppets volume 1](https://www.youtube.com/watch?v=UFIuBM4sHdM&t=268s) | Nov 11 – Dec 14, 2022 | 5 |
| 318 | [Aurora Phantom](https://www.youtube.com/watch?v=emq8SR9lzrI&t=2s) | Oct 13 – Oct 26, 2022 | 5 |
| 319 | [Puppets volume 2](https://www.youtube.com/watch?v=Ho_j2ZZiNgw&t=77s) | Nov 18 – Dec 14, 2022 | 5 |
| 321 | [Blazing Dynast](https://www.youtube.com/watch?v=dc04iEJu6Wg&t=2s) | Dec 9 – Dec 28, 2022 | 5 |

## Japanese footage, 2023–2024

These are **quest** screens. They show the poster and reward preview. The period is the regional master’s quest window. The Global notice numbers refer to the pinned archive. These videos do not establish the JP draw cost for sets 322–331. Existing prices are unchanged. See [draw and stock evidence](variation-stock.md) for the limits of the available material.

| Set | Quest screen | Quest dates, JST | Global notice |
| ---: | --- | --- | ---: |
| 322 | [Tempestuous Daemon](https://www.youtube.com/watch?v=E4XuFZL1DNo&t=2s) | Jan 13 – Jan 30, 2023 | 918 |
| 323 | [Aurora Senior Officer](https://www.youtube.com/watch?v=Ve5TuBzuM_8&t=140s) | Mar 10 – Mar 27, 2023 | 1015 |
| 324 | [Puppets rerun](https://www.youtube.com/watch?v=TF5XAK19TzM&t=2s) | May 8 – Jun 9, 2023 | 1116 |
| 325 | [Gloomy Dynast](https://www.youtube.com/watch?v=1PmElXpY6WI&t=2s) | May 12 – May 29, 2023 | 1122 |
| 327 | [Cascading Resentful Witch](https://www.youtube.com/watch?v=tuLeRR45zco&t=2s) | Jun 16 – Jul 3, 2023 | 1176 |
| 328 | [Blazing Personality Amalgam](https://www.youtube.com/watch?v=dTPO4_-Y7Ik&t=2s) | Jul 7 – Jul 24, 2023 | 1218 |
| 329 | [Aurora Dynast rerun](https://www.youtube.com/watch?v=58xUnPDrENU&t=2s) | Jul 24 – Aug 7, 2023 | 1244 |
| 330 | [Gloomy Binding Oculus](https://www.youtube.com/watch?v=vkR8FTnT1o0&t=120s) and [three drops](https://www.youtube.com/watch?v=vkR8FTnT1o0&t=124s) | Jul 31 – Aug 14, 2023 | 1254 |
| 331 | [Witch rerun](https://www.youtube.com/watch?v=WuML536TxNE&t=256s) and [three ticket bonuses](https://www.youtube.com/watch?v=WuML536TxNE&t=288s) | Aug 25 – Sep 11, 2023 | 1310 |
| 332 | [Blazing Mage](https://www.youtube.com/watch?v=2gYSQPMlA9E&t=164s) | Aug 31 – Sep 19, 2023 | 1323 |
| 333–335 | [Nelgel the Netherfiend](https://www.youtube.com/watch?v=_nkXvMRMVU8&t=121s) | Oct 6 – Nov 6, 2023 | 1381, 1391, 1397 |
| 336 | [Cascading Phantom](https://www.youtube.com/watch?v=OAvo09e9Ttg&t=2s) | Nov 10 – Nov 24, 2023 | 1432 |
| 337–338 | [Tempestuous Armed Aberration](https://www.youtube.com/watch?v=y4jdebiOezM&t=2s) | Dec 8 – Dec 31, 2023 | 1489, 1511 |
| 339 | [Cascading Personality Amalgam](https://www.youtube.com/watch?v=wr2n2lbN8g8&t=2s) | Jan 5 – Jan 22, 2024 | 1570 |
| 340 | [Blazing Binding Oculus](https://www.youtube.com/watch?v=9_vTY7fKoQU&t=2s) | Jan 31 – Feb 18, 2024 | 1598 |

## Repeating the comparison

Run `python -m pytest android/tests/test_variation_schedule.py` after preparation. Set `BUNKER_TEST_MASTER` and `BUNKER_TEST_JP_MASTER` to the two regional final masters for generated-table checks. Set `BUNKER_TEST_MASTER_ARCHIVE` to the archive’s `db/bin` directory with `GL` and `JP` subdirectories for the 70 source snapshots. The Go tests `TestCalendarVariationBoxes` and `TestOpenVariationBoxes` compare the served banners and draw periods with the generated routes and check ticket handling. Use `REINCOMP_TEST_CALENDAR` for Calendar and `BUNKER_TEST_OPEN_MASTER` for Everything Open.
