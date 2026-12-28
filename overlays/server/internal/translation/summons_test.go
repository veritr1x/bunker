package translation

import (
	"bytes"
	"crypto/md5"
	"fmt"
	"os"
	"path/filepath"
	"testing"
)

func TestRegionalDirectoryTags(t *testing.T) {
	native := map[string][]byte{
		"ui)help)ja)page": nil, "ui)help)ko)page": nil,
		"ui)gacha)en)chapter_16)banner": nil, "ui)gacha)en)chapter_22)banner": nil,
	}
	old := []byte("ui/gacha/ja,ui)gacha)en)limited_02)appeal)0002,ui)gacha)ja)limited_02)appeal)0002\nui/help/ja,ui)help)ko)page\nui/help/ko,ui)help)ko)page\nui/help/ja,ui)help)ko)page\nui/gacha/en/chapter_16,ui)gacha)en)chapter_22)banner\n")
	want := "ui/gacha/ja,ui)gacha)ja)limited_02)appeal)0002\nui/help/ja,ui)help)ja)page\nui/help/ko,ui)help)ko)page\nui/help/ja,ui)help)ja)page\nui/gacha/en/chapter_16,ui)gacha)en)chapter_16)banner\nui/gacha/en/chapter_22,ui)gacha)en)chapter_22)banner\n"
	if got := repairSummonTags(old, native, nil); string(got) != want {
		t.Fatalf("unexpected folders: %s", got)
	}
}

func TestNativeSummonPanelTags(t *testing.T) {
	const (
		cross   = "ui)gacha)ja)step_up_537001)appeal)0001"
		xmas    = "ui)gacha)ja)step_up_539001)appeal)"
		missing = "ui)gacha)en)step_up_507001)appeal)0001"
	)
	native := map[string][]byte{cross: nil, xmas + "0003": nil, xmas + "0001": nil, missing: nil}
	data := []byte("other,unchanged\r\nui/gacha/ja/step_up_537001/appeal," + cross + "," + xmas + "0003\n" +
		"ui/gacha/en/step_up_507001," + missing)
	want := "other,unchanged\r\nui/gacha/ja/step_up_537001/appeal," + cross + "\n" +
		"ui/gacha/en/step_up_507001," + missing + "\nui/gacha/en/step_up_507001/appeal," + missing + "\n" +
		"ui/gacha/ja/step_up_539001/appeal," + xmas + "0001," + xmas + "0003\n"
	got := repairSummonTags(data, native, nil)
	if string(got) != want || !bytes.Equal(got, repairSummonTags(got, native, nil)) {
		t.Fatalf("incorrect or unstable groups: %s", got)
	}
}

func TestSummonPanelTags(t *testing.T) {
	r := newRoots(t)
	rev := filepath.Join(r.asset, "assets/revisions/0")
	file := filepath.Join(rev, "resources/tag.txt")
	old := []byte("existing,a\nexisting,b\nui/gacha/en/limited_10/appeal,keep\n")
	if err := writeFileAtomic(file, old, 0644); err != nil {
		t.Fatal(err)
	}
	template := listItemBody("oldTag", "tag.txt", uint64(len(old)), 0, fmt.Sprintf("%x", md5.Sum(old)))
	list := append(protoVarint(1, 817), protoBytes(4, template)...)
	movie := protoBytes(4, listItemBody("movie", "movie.mp4", 10, 0, "unchanged"))
	list = append(list, movie...)
	if err := os.WriteFile(filepath.Join(rev, "list.bin"), list, 0644); err != nil {
		t.Fatal(err)
	}
	tr := start(t, r, translateUI)
	entries := map[string]Entry{
		"banner": {Path: "ui)gacha)en)limited_80)banner"},
		"bonus":  {Path: "ui)gacha)en)limited_80)appeal)0001"},
		"native": {Path: "ui)gacha)en)limited_10)appeal)0001"},
		"two":    {Path: "ui)gacha)ko)step_up_500001)appeal)0002"},
		"one":    {Path: "ui)gacha)ko)step_up_500001)appeal)0001"},
	}
	tags, err := buildSummonTags(rev, filepath.Join(tr.bannersDir, "summons"), template, nil, entries, map[string]bool{"oldTag": true})
	if err != nil || tags == nil || tags.ObjectID == "oldTag" {
		t.Fatalf("panel tags: %+v, %v", tags, err)
	}
	tr.banners = &Banners{ID: "summons", Tags: tags}
	h := tr.Wrap(next(r))
	patched := get(t, h, listURL)
	if bytes.Contains(patched, template) || !bytes.Contains(patched, movie) || !bytes.Contains(patched, protoBytes(4, newEntry(template, *tags, 0))) {
		t.Fatal("wrong resource record changed")
	}
	url := "/rrrrr/unso-1-resources/"
	got := get(t, h, url+tags.ObjectID+"?alt=media")
	want := string(old[:len(old)-1]) + ",ui)gacha)en)limited_10)appeal)0001\n" + "ui/gacha/en/limited_80/appeal,ui)gacha)en)limited_80)appeal)0001\n" +
		"ui/gacha/ko/step_up_500001/appeal,ui)gacha)ko)step_up_500001)appeal)0001,ui)gacha)ko)step_up_500001)appeal)0002\n"
	if string(got) != want || uint64(len(got)) != tags.Size || fmt.Sprintf("%x", md5.Sum(got)) != tags.MD5 {
		t.Fatalf("panel tags: %s", got)
	}
	if string(get(t, h, url+"oldTag")) != "ORIGINAL" || string(get(t, h, url+"movie")) != "ORIGINAL" {
		t.Fatal("intercepted an original resource")
	}
	if data, err := os.ReadFile(file); err != nil || !bytes.Equal(data, old) {
		t.Fatal("changed the original tag file")
	}
}

func TestSummonSpecsKeepPartNames(t *testing.T) {
	images := map[string]string{"limited_80)banner": "a", "limited_160)title_logo": "b", "step_up_502001)appeal)0005": "c"}
	specs := summonSpecs(images)
	if len(specs) != 7 {
		t.Fatal(len(specs))
	}
	for _, s := range specs {
		if len(s.Path) != len(s.Template) || s.WebP != images[s.Path[len("ui)gacha)en)"):]] {
			t.Errorf("invalid template: %+v", s)
		}
	}
}
