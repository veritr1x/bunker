package service

import (
	"context"
	"slices"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/model"
)

// Healer/Support and Mama's Choice reuse artwork across distinct draws.
func TestSummonListShowsEachBannerOnce(t *testing.T) {
	holder, users := harness(t)
	cat := holder.Get()
	banner := map[int32]string{}
	runs := map[string]int{}
	for _, e := range cat.GachaEntries {
		banner[e.GachaId] = e.BannerAssetName
		if e.BannerAssetName == "limited_506" {
			runs[e.BannerAssetName]++
		}
	}
	if runs["limited_506"] < 2 {
		t.Skip("needs the summon rules' reruns of 506")
	}
	srv := NewGachaServiceServer(users, users, holder)
	resp, err := srv.GetGachaList(context.Background(), &pb.GetGachaListRequest{GachaLabelType: []int32{model.GachaLabelPremium}})
	if err != nil {
		t.Fatal(err)
	}
	listed := map[string][]int32{}
	for _, g := range resp.Gacha {
		if name := banner[g.GachaId]; name != "" {
			listed[name] = append(listed[name], g.GachaId)
		}
	}
	for _, id := range []int32{506, 507, 9505061, 9505062, 9505071, 9505072, 970010, 970011} {
		if !slices.Contains(listed[banner[id]], id) {
			t.Errorf("missing %d, got %v", id, listed[banner[id]])
		}
	}
	for name, ids := range listed {
		maxRuns := 1
		switch name {
		case "limited_506", "limited_507":
			maxRuns = 3
		case "limited_410", "confirm_weapon":
			maxRuns = 2
		}
		if len(ids) > maxRuns {
			t.Errorf("%s listed %d times: %v", name, len(ids), ids)
		}
	}
}

// Summons without a banner name are never merged.
func TestFirstOfBannerKeepsUnnamedSummons(t *testing.T) {
	seen := bannerSeen{}
	if !seen.first("limited_506") || seen.first("limited_506") || !seen.first("") || !seen.first("") {
		t.Fatal("first of a banner")
	}
}
