package masterdata

import (
	"reflect"
	"testing"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestFilterDatesForEventSummonLevels(t *testing.T) {
	setEventSummons(testEventFile())
	defer setEventSummons(eventSummonsFile{})
	const start = 1700000000000
	entries := []store.GachaCatalogEntry{
		{GachaId: 340001, GachaLabelType: model.GachaLabelEvent, StartDatetime: start},
	}
	got := filterDates(entries, summonRulesFile{}, filterTables{}, false, nil)
	if !reflect.DeepEqual(got, map[string]int64{"s340001": start, "s340002": start}) {
		t.Fatal(got)
	}
}

func TestFilterDates(t *testing.T) {
	const first, later = 1640000000000, 1700000000000
	entries := []store.GachaCatalogEntry{
		{GachaId: 12, GachaLabelType: model.GachaLabelPremium, BannerAssetName: "shared", StartDatetime: alwaysOpenStart},
		{GachaId: 13, GachaLabelType: model.GachaLabelPremium, BannerAssetName: "shared", StartDatetime: later},
		{GachaId: 14, GachaLabelType: model.GachaLabelPremium, StartDatetime: 946684800000},
		{GachaId: 15, GachaLabelType: model.GachaLabelChapter, RelatedMainQuestChapterId: 1},
		{GachaId: 16, GachaLabelType: model.GachaLabelChapter, RelatedEventQuestChapterId: 12},
		{GachaId: 17, GachaLabelType: model.GachaLabelPremium, StartDatetime: later},
	}
	file := summonRulesFile{
		New:   []newSummon{{Id: 12, Start: first, JPStart: later}},
		Rules: map[int32]summonRule{17: {Start: first}},
	}
	events := []EntityMEventQuestChapter{
		{EventQuestChapterId: 12, StartDatetime: later},
		{EventQuestChapterId: 13, StartDatetime: alwaysOpenEnd},
		{EventQuestChapterId: 14, StartDatetime: alwaysOpenStart},
	}
	story := []EntityMMainQuestChapter{{MainQuestChapterId: 1, StartDatetime: 946713600000}}
	shops := []EntityMShop{
		{ShopId: 12, ShopGroupType: 1, StartDatetime: first},
		{ShopId: 13, ShopGroupType: 4, StartDatetime: later},
		{ShopId: 14, ShopGroupType: 4, StartDatetime: alwaysOpenEnd},
	}
	tables := filterTables{events: events, chapters: story, shops: shops}
	want := map[string]int64{"q12": later, "shop12": first, "shop13": later, "s12": first, "s13": later, "s15": gametime.Launch + gametime.FirstSummons, "s16": later, "s17": first}
	if got := filterDates(entries, file, tables, false, nil); !reflect.DeepEqual(got, want) {
		t.Fatal(got)
	}
	jp := filterDates(entries, file, tables, true, nil)
	if jp["s12"] != later || jp["s17"] != later || jp["s15"] != gametime.JapanLaunch+gametime.JapanFirstSummons {
		t.Fatal(jp)
	}
	if entries[0].StartDatetime != alwaysOpenStart {
		t.Fatal("date sort changed the live draw window")
	}
}

func TestFilterDatesReturningEvents(t *testing.T) {
	// Global Blood Oath's Edge has one playable row in a compact master.
	// Calendar keeps both copies and shifts the dates into the current loop.
	const debut, rerun, offset = 1633658400000, 1655085600000, 280 * 7 * 86400000
	tables := filterTables{
		events: []EntityMEventQuestChapter{{EventQuestChapterId: 506, StartDatetime: rerun}},
		shops:  []EntityMShop{{ShopId: 6029, StartDatetime: rerun}, {ShopId: 21, StartDatetime: rerun}},
	}
	got := filterDates(nil, summonRulesFile{}, tables, false, nil)
	if got["first.q506"] != debut || got["q506"] != rerun || got["first.shop6029"] != debut ||
		got["shop6029"] != rerun || got["first.shop21"] != 0 {
		t.Fatal(got)
	}
	if jp := filterDates(nil, summonRulesFile{}, tables, true, nil); jp["first.q506"] != 1620439200000 {
		t.Fatal(jp)
	}
	cal := &gametime.Calendar{LoopStart: gametime.Launch + offset, LaunchMillis: gametime.Launch}
	tables.events = []EntityMEventQuestChapter{
		{EventQuestChapterId: 506 + chapterRunStep, StartDatetime: rerun + offset},
		{EventQuestChapterId: 506, StartDatetime: debut + offset},
	}
	got = filterDates(nil, summonRulesFile{}, tables, false, cal)
	if got["first.q10000506"] != debut || got["q10000506"] != rerun || got["q506"] != debut || got["first.q506"] != 0 {
		t.Fatal(got)
	}
}

func TestFilterDatesSummonOrigins(t *testing.T) {
	const first, later = 1640000000000, 1700000000000
	entries := []store.GachaCatalogEntry{
		{GachaId: 10107, GachaLabelType: model.GachaLabelPremium, StartDatetime: later},
		{GachaId: 10094, GachaLabelType: model.GachaLabelPremium, StartDatetime: first},
		{GachaId: 329001, GachaLabelType: model.GachaLabelEvent, StartDatetime: later},
	}
	file := summonRulesFile{New: []newSummon{{Id: 10107, Lineup: 10094, Start: later}}}
	got := filterDates(entries, file, filterTables{}, false, nil)
	if got["s10107"] != later || got["first.s10107"] != first || got["first.s329001"] != 1646100000000 {
		t.Fatal(got)
	}
}

func TestFilterDatesOriginalCalendar(t *testing.T) {
	const first, later, offset = 1640000000000, 1700000000000, 280 * 7 * 86400000
	for _, launch := range []int64{gametime.Launch, gametime.JapanLaunch} {
		cal := &gametime.Calendar{LoopStart: launch + offset, LaunchMillis: launch}
		tables := filterTables{
			events: []EntityMEventQuestChapter{{EventQuestChapterId: 12, StartDatetime: later + offset}},
			shops: []EntityMShop{
				{ShopId: 12, ShopGroupType: 1, StartDatetime: first + offset},
				{ShopId: 13, ShopGroupType: 4, StartDatetime: later + offset},
				{ShopId: 14, StartDatetime: 946684800000 + offset},
				{ShopId: 15, StartDatetime: alwaysOpenEnd},
			},
			chapters: []EntityMMainQuestChapter{{MainQuestChapterId: 1, StartDatetime: first + offset}},
		}
		entries := []store.GachaCatalogEntry{
			{GachaId: 12, GachaLabelType: model.GachaLabelPremium, StartDatetime: later + offset},
			{GachaId: 13, GachaLabelType: model.GachaLabelChapter, RelatedMainQuestChapterId: 1},
		}
		// A paired or regional run can differ from the fallback notice.
		file := summonRulesFile{New: []newSummon{{Id: 12, Start: first}}}
		want := map[string]int64{"s12": later, "s13": first, "q12": later, "shop12": first, "shop13": later}
		for _, original := range []bool{false, true} {
			cal.OriginalDates = original
			if got := filterDates(entries, file, tables, cal.Japanese(), cal); !reflect.DeepEqual(got, want) {
				t.Fatal(got)
			}
		}
		if entries[0].StartDatetime != later+offset || tables.shops[0].StartDatetime != first+offset {
			t.Fatal("date sort changed the calendar window")
		}
	}
}
