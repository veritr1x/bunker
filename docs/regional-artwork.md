# Global and JP artwork repairs

## What was checked

The game server, Content Patcher and Archives use different lookups. The checks used both regional masters and the original Android asset list. For each region the server was tested with the latest runs, with all choices explicitly selected and with calendar replay. Checks covered the served list, tag membership, downloaded Unity bundles and decoded pixels. A running Unity client was not inspected.

| Decoded images or checked lookups | Global | JP |
| --- | ---: | ---: |
| Content Patcher summons | 585 / 585 | 590 / 590 |
| Content Patcher Records | 83 / 83 | 89 / 89 |
| Content Patcher Variations | 35 / 35 | 35 / 35 |
| Content Patcher bonuses | 61 / 61 | 61 / 61 |
| Archives summon list | 600 / 600 | 609 / 609 |
| Archives dated summon timeline | 553 / 553 | 569 / 569 |
| Archives dated home rows with asset names | 625 / 625 | 683 / 683 |
| Active banner and title pairs with all choices selected | 657 / 657 | 662 / 662 |

The server preserves the game's original files. These repairs affect image delivery and the Archives index. They leave the run selection, dates in masterdata, shop targets, summon pools, prices and tickets intact. The 13 optional summons on JP were tested with their selections enabled. Their stored home rows do not make them available in normal replay.

## Evidence for the artwork

The [home lookup table](../app/archive/static/quest_art/home_banners.json) is shared by the server and Archives. For 31 missing JP home placements it has 29 distinct keys. Two pairs of runs share keys 518 and 525. The recordings below establish the event identities. They do not establish that every run used exactly the same small home strip.

| JP home key | Surviving source | YouTube check |
| --- | --- | --- |
| 518 | Valley of Light, quest strip 503 | [December 20–31, 2021](https://www.youtube.com/watch?v=lKM-JtORLW0&t=2s) |
| 525 | Seat of Shadow, rerun strip 579 | [March 22–31, 2022](https://www.youtube.com/watch?v=ZaAHzG16WsQ&t=2s) |
| 529 | Coffin of Repose, strip 508 | [April 26–May 9, 2022](https://www.youtube.com/watch?v=1qxWctfOPko&t=2s) |
| 530 | Path of Longing, strip 511 | [May 20–June 6, 2022](https://www.youtube.com/watch?v=OG58s4Qwa5I&t=2s) |
| 533 | Rhythm's Citadel, separate event and mission strips 513 | [June 20–July 4, 2022](https://www.youtube.com/watch?v=4Vt2VRNnlg8&t=8s) |
| panelmission_974_02 | Star rerun 1024, panel mission 1 | [Star mission screen](https://www.youtube.com/watch?v=b764_HaHAlw&t=12s) |
| panelmission_991_01 | Empress 941, panel mission 3 | [Empress mission screen](https://www.youtube.com/watch?v=AoyD-_Fq8vc&t=25s) |

The original Japanese mission 948 image survives under the mission directory. Both 947 images survive in English and Korean. JP uses the English originals when the Japanese versions are absent. Missions 938, 946 and 953 share the Japanese NieR Day mission label with 904, which supplies the original NieR Day artwork. This last substitution is supported by the mission labels and bundle, without a matching video of the original strip.

Ten shop and mission placements use nine newly typeset Japanese cards. Shops 1006 and 1037 have the same name. The cards use shop names 107, 109 and 110 and mission labels 1033, 1037, 1057, 1074, 1076 and 1081. The original campaign illustrations were unavailable. Five notice placements use the game's generic Japanese information card. They are item 921, campaigns 919, 976 and 987, and event 994. No unrelated event art or offer was assigned to those notices.

## Summons and tags

- [The Fio recording](https://www.youtube.com/watch?v=qGiS62FtyKA&t=30s) shows the regular and paid offers. Replay can request the regular offer at limited_11, so the server also provides the existing limited_05 Fio strip there.
- [Yuletide Wishes](https://www.youtube.com/watch?v=hvYmgVn5E9Q&t=16s) shows the paid Akeha offer. The exchange card for Global 9000040 or JP 9000035 can use the art from step_up_503001 only for shard 8021 with a matching opening time. The exchange keeps its own title and link.
- JP 22 and 32 have zero-length placements. They remain accessible in Archives as undated entries with the information tile. Summon 617 uses its surviving shard icon 8170. The weekly entry 10016 uses its own surviving banner. The two Bonus Summons cards retain their September and October labels.
- The 41 untagged panels, three incorrectly filed Japanese panels, and panels previously grouped only under a parent folder now have their own language and campaign appeal tags. The 25 missing Japanese first panels use the same campaigns' English originals. The shared catalogue with every choice selected contained 2,914 panel paths, each filed under its exact appeal tag.
- For 539001, all five numbered files and the overview belong to its own directory. Original notices 848 and 821 identify the Christmas and crossover offers respectively. The crossover's folder 537001 contains three steps and its overview. No matching video of the 2022 five-step offer was found. The tag repair follows each original file's path and leaves the game offers unchanged.
- Event 317 uses the Korean file with the extra underscore. Event 320 uses the longer original English and Korean filenames. Event 312 uses the Japanese original for missing Global strips. Chapter 22, the limited_02 and limited_49 groups, and localized help directories use their own files. The valid Korean limited_519 panel numbered 001 stays intact.

## Notice pack

The rebuilt pack changes five Anecdotes files. It reuses the original panel-open effect and back button from elsewhere in the pack, and supplies three new decorations for missing or invalid headers and the carousel arrow. The 19 unreferenced images remain available. The game articles, Grab Bag titles, linked artwork and campaign data are unchanged from the Grab Bag pack. The launcher recognizes the preceding pack by size and SHA-256 and preserves customized archives. The server and Archives changes require an updated build as well as the pack.
