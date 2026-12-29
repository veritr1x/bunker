# Record exchanges and original runs

The [run list](record-exchanges.csv) gives the original chapter window, banner ID, quest count, shop, currency IDs, offer count and source master for every Record. Global has 82 runs across 52 chapters. Its optional 83rd entry uses Japan's original Cage. Japan has 89 runs across 53 chapters.

Both regions have 45 Record titles. Content and the Archive number repeat appearances by release date within each region, even when the chapter ID changes. The CSV's `Run` column counts runs within a chapter for saved selections. The optional Japanese Cage does not affect Global run numbers.

For example, the last three Happy Home runs share banner 555. Each has its own medal exchange.

| Happy Home | Global start | JP start | Chapter | Shop | Medal IDs |
| --- | --- | --- | ---: | ---: | --- |
| Run 1 | Aug 17, 2022 | Aug 18, 2022 | 542 | 6039 | 89–91 |
| Run 2 | Feb 5, 2023 | Feb 6, 2023 | 542 | 6058 | 134–136 |
| Run 3 | Aug 3, 2023 | Aug 4, 2023 | 572 | 6083 | 196–198 |
| Run 4 | Feb 28, 2024 | Feb 29, 2024 | 587 | 6102 | 243–245 |

## The Cage of Reincarnation

| Region and chapter | Original quest dates | Banner | Shop | Currency IDs | Independent evidence |
| --- | --- | ---: | ---: | --- | --- |
| Japan 500 | Feb 18 – Mar 31, 2021 JST | 500 | 6001 | 5 gold, 6 silver, 7 copper | [Japanese guide to the three medals](https://gamepedia.jp/nier-reincarnation/archives/418) |
| Global 510, run 1 | Jul 28 – Sep 7, 2021 PST | 510 | 6008 | 25 | [Original quest screen at 20:39](https://www.youtube.com/watch?v=LGxb1SfaLeM&t=1239s) |
| Global 510, run 2 | Feb 22 – Mar 14, 2022 PST | 982 | 6020 | 46 | [February 2022 coverage confirms the return and closing date](https://noisypixel.net/nier-reincarnation-1-year-anniversary-automata-collab/) |
| Global 510, run 3 | Mar 30 – May 7, 2023 PST | 559 | 6064 | 149 bronze, 150 silver, 151 gold | [Event notice 1057 describes the dates and multiple medal types](https://nierrein.guide/notice/1057) |

Global masters `20210730022731` and `20210805185120` park chapter 500 in January 2099. The dates are placeholders. The JP master `20210219115132` dates its live run, and the JP shop and quest tables agree on the three currencies. Global's optional entry uses those JP dates. The first Global recording shows the single medal and the same end date as the Global chapter row.

Fresh builds and Everything open keep the latest regional run of each title. Both regions open 45 Records by default. Happy Home opens only Run 4, chapter 587. Global Cage opens chapter 510 with banner 559, shop 6064 and medals 149–151. Earlier exchanges stay available for saved medals. Chapter 500 and shop 6001 require an explicit selection on Global. In JP, chapter 500 is the first Cage run and can be selected under Custom banners.

In Custom, each run has its own checkbox, dates, quests, medal drops and exchange. Selecting multiple runs opens their shops together unless Record exchanges are switched off. The Archive timeline always lists all 82 Global or 89 JP runs. The optional Japanese Cage has a detail page on Global but no Global timeline entry. The Archive uses UTC, while the picker shows original regional dates.

The [Japanese event chronology](https://w.atwiki.jp/nier_rein/pages/33.html) confirms the July 2021 and February 2022 Cage dates, as well as the December 2021 Valley, January 2022 City and March 2022 Seat reruns. See also [Dengeki’s July announcement](https://dengekionline.com/articles/89761/) and [Japanese coverage of the Automata return](https://www.youtube.com/watch?v=eeNImSB1wlk). The numeric IDs come from the dated masters in the run list.

### Japanese rerun posters

The shared asset pack lacks six JP quest posters. The master IDs, dates and exchanges stay intact. The game, picker and Archive use substitutes only when the requested artwork is missing. The videos below show the Japanese quest selection screen with the date range and poster together. The IDs come from the [dated master rows](record-exchanges.csv).

| JP ID | Record | Second run master | JP footage | Artwork when missing |
| ---: | --- | --- | --- | --- |
| 518 | Valley of Light | `20211229234226` | [Dec 20–31, 2021 at 0:02](https://www.youtube.com/watch?v=lKM-JtORLW0&t=2s) | [Reconstructed 518](../app/archive/static/quest_art/event_banner_518.png) |
| 520 | City of Discontent | `20220128212302` | [Jan 21–31, 2022 at 0:03](https://www.youtube.com/watch?v=I5Xnfs0XW2k&t=3s) | 577, matching rerun |
| 523 | The Cage of Reincarnation | `20220314104155` | [Feb 23–Mar 15, 2022 at 0:03](https://www.youtube.com/watch?v=vj6_Rbt1Upo&t=3s) | 559, matching collaboration rerun |
| 525 | Seat of Shadow | `20220328100348` | [Mar 22–31, 2022 at 0:02](https://www.youtube.com/watch?v=ZaAHzG16WsQ&t=2s) | 579, matching rerun |
| 529 | Coffin of Repose | `20220506160646` | [Apr 26–May 9, 2022 at 0:02](https://www.youtube.com/watch?v=1qxWctfOPko&t=2s) | [Reconstructed 529](../app/archive/static/quest_art/event_banner_529.png) |
| 533 | Rhythm's Citadel | `20220630162737` | [Jun 20–Jul 4, 2022 at 0:08](https://www.youtube.com/watch?v=4Vt2VRNnlg8&t=8s) | [Reconstructed 533](../app/archive/static/quest_art/event_banner_533.png) |

The Japanese textures for 577, 559 and 579 match the portraits, backgrounds and rerun labels visible in the footage. The 2023 JP masters use 577 and 559 directly. For Seat of Shadow the November 2023 JP master reuses 525, while Global uses 579 for the same exchange (6090). The Japanese 579 texture survives in the shared pack. Global's February 2022 Cage still uses 982.

The Japanese [poster images](https://drive.google.com/drive/folders/1l2LK0o9E_zbuGsN4gYHJPt_D1GuFF8R6) and [bundle archive](https://drive.google.com/drive/folders/1iWvuUGNhrCDDkQATNMEWwrOjyhb1ob0p) checked for 518, 529 and 533 lack the original quest posters. These three files are approved AI-assisted reconstructions. They use the JP titles from 503, 508 and 513 and the rerun heading 復刻イベントクエスト from 577. The footage guided the framing and colors. The dark valley composition follows Global 575. The staff and sword portraits draw on the matching Japanese quest and home banners.

Both the December 2021 and September 2023 JP Valley reruns request 518 (exchanges 6015 and 6086). JP Coffin uses 529 (6025), and JP Citadel uses 533 (6030). The game, content picker and Archive timeline share the same 402 × 490 PNGs. The original first-run bundles supply only the Unity sprite geometry. An installed original rerun bundle still takes precedence.

The local notice pack includes the same three PNGs at `web/bunker/banners/ja/event_banner_<id>.png`. Rebuild the synced copy with `python scripts/notices.py`. The pinned source pack stays unchanged.

## Other corrections

| Record | What changed | Supporting evidence |
| --- | --- | --- |
| Coffin of Repose 508 | The 30 Global quests pay medal 22 for shop 6005. | [Global quest screen at 0:02](https://www.youtube.com/watch?v=83SGdIn8tBk&t=2s) and [event guide](https://nierrein.guide/event/record-coffin-of-repose) |
| Path of Longing 511 | The 30 Global quests pay medal 27 for shop 6007. | [Global quest screen at 0:00](https://www.youtube.com/watch?v=APGXiqFXy-I) and [event guide](https://nierrein.guide/event/record-path-of-longing) |
| Rhythm's Citadel 513 | The 30 Global quests pay medal 29 for shop 6010. | [Very Hard drops at 0:02](https://www.youtube.com/watch?v=LsPL9smaYb0&t=2s) and [event guide](https://nierrein.guide/event/record-rhythms-citadel) |
| Garden of Benediction 512 | The first Global preview and validity period use medal 28 for shop 6009. The next run uses 93015 for shop 98013. | [First Global banner and medal at 0:02](https://www.youtube.com/watch?v=tRPCO8R15lY&t=2s). The original asset 512 was overwritten. Reconstructed banner 900 restores the first image. |
| Den of Madness 501 | The first Global preview uses 33 for shop 6013. The first JP shortcut uses 9 for shop 8001. | [Global event guide](https://nierrein.guide/event/record-den-of-madness), Global master `20220127172403` and JP master `20210312165311` |
| Pure Hills 502 | Both regions' first two shortcuts use 10 for shop 9001 and 52 for shop 6024. | [2021 Replicant event report](https://www.reddit.com/r/NieRReincarnation/comments/pkl8dn), Global masters `20211006030615` and `20220509193455` |
| Town of Deceit 514 | Both regions' first shortcut uses 31 for shop 6011. | [First Global event guide](https://nierrein.guide/event/record-town-of-deceit), Global master `20220609192142` and JP master `20211005103144` |
| Chamber of Prayer 515 | Global uses banner 515 in March 2022 and 538 in July 2022. | [Event history](https://nierrein.guide/events) and Global masters `20220331010137`, `20220720173230` and `20220728183142` |
| Stronghold of Desolation 524 | The second shortcut in both regions uses 108 for shop 6048, which accepts 108, 109 and 110. | [November 2022 exchange notice](https://www.reddit.com/r/NieRReincarnation/comments/z1p5tn), Global master `20221204234655` and JP master `20221201154923` |

## How to verify a mapping

1. Use the named regional master from the run. Follow the chapter's sequence group through the quest sequences, pickup groups and battle drops. Collect consumable item IDs from drops. First-clear rewards can include unrelated items.
2. Follow the chapter link to the shop. Resolve the shop's cell group, cells and shop items. Check the price type, currency and amount for every offer. The CSV records the currencies agreed on by drops and prices. Some historical links have stale possession IDs even in the live data, so the shortcut and preview use a currency the quests actually award and the shop accepts.
3. Use footage and notices to check what players saw. These sources generally omit internal IDs. The CSV's banner column records the live master ID. Global uses the restored Garden image described above. Japan keeps its local banner selection.
4. Set `BUNKER_TEST_MASTER` and `BUNKER_TEST_JP_MASTER` to the unpatched final regional masters and `BUNKER_TEST_MASTER_ARCHIVE` to the archive's `db/bin` directory. Run `python -m pytest android/tests/test_record_exchanges.py android/tests/test_content_editions.py` in the prepared Bunker environment. These tests compare the run list with 139 historical files and verify the picker, playable chapters, shops and Archive timelines across both regions. The optional entry and independent shop switch are covered in `android/tests/test_library_story_order.py`.
