// The JP archive includes Global-only summons without Japanese artwork.
// Use each campaign's own images when the Japanese entries are absent.
package translation

import "fmt"

func japaneseSummonArt() []bannerSpec {
	var specs []bannerSpec
	for _, id := range []int{
		9001, 9003, 9004, 9005, 9006, 9007, 9008, 9009, 9010, 9011, 9012, 9013, 9014,
		9015, 9017, 9018, 9019, 9020, 9021, 9022, 9023, 9025, 9026, 9027, 9028,
	} {
		for _, part := range []string{"banner", "title_logo", "mom_banner"} {
			suffix := fmt.Sprintf(")limited_%d)%s", id, part)
			specs = append(specs, bannerSpec{
				Path: "ui)gacha)ja" + suffix, Template: "ui)gacha)en" + suffix,
				Old: ")en)", New: ")ja)", Also: [][2]string{{"/en/", "/ja/"}},
			})
		}
	}
	return specs
}
