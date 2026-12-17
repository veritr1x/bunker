// Local external gameplay rules are a separate layer. Reading the layer never
// replaces the player's saved preferences or rewrites an existing inventory.
package mods

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"log"
	"math"
	"os"
	"path/filepath"
)

type externalGrant struct {
	Item   int32  `json:"item"`
	To     string `json:"to"`
	Amount int32  `json:"amount"`
}

type externalRules struct {
	Challenge int32           `json:"challenge"`
	Grants    []externalGrant `json:"grants"`
}

func withExternal(path string, base Settings) Settings {
	if filepath.Base(path) != "mods.json" {
		return base
	}
	file, err := os.Open(filepath.Join(filepath.Dir(path), "external-gameplay.json"))
	if err != nil {
		if !os.IsNotExist(err) {
			log.Printf("[mods] cannot read external settings: %v", err)
		}
		return base
	}
	defer file.Close()
	const limit = 1 << 20
	data, err := io.ReadAll(io.LimitReader(file, limit+1))
	if err != nil || len(data) > limit {
		log.Print("[mods] unreadable or oversized external settings")
		return base
	}
	out, err := mergeExternal(data, base)
	if err != nil {
		log.Printf("[mods] ignoring invalid external settings: %v", err)
		return base
	}
	return out
}

func mergeExternal(data []byte, base Settings) (Settings, error) {
	// Seed with the base so an omitted field inherits the user's setting.
	doc := struct {
		Settings Settings `json:"settings"`
		externalRules
	}{Settings: base}
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&doc); err != nil {
		return base, err
	}
	if decoder.Decode(new(any)) != io.EOF || doc.Challenge < 1 || doc.Challenge > MaxChallengeBonus {
		return base, errors.New("invalid rule document or challenge multiplier")
	}
	if err := doc.Settings.Validate(); err != nil {
		return base, err
	}
	seen := make(map[int32]bool)
	for _, grant := range doc.Grants {
		if grant.Item <= 0 || seen[grant.Item] || grant.Amount <= 0 || (grant.To != "gold" && grant.To != "gems") {
			return base, errors.New("invalid or duplicate grant conversion")
		}
		seen[grant.Item] = true
	}
	if doc.Challenge > 1 || len(doc.Grants) > 0 {
		doc.Settings.external = &doc.externalRules
	}
	return doc.Settings, nil
}

func (s Settings) externalBonus() int32 {
	if s.external != nil {
		return s.external.Challenge
	}
	return 1
}

func (s Settings) hasExternalGrants() bool {
	return s.external != nil && len(s.external.Grants) > 0
}

// ExternalGrant is called once on the original incoming consumable.
// The resulting currency cannot recursively trigger another conversion.
func (s Settings) ExternalGrant(id, count int32) (string, int32, bool) {
	if count > 0 && s.hasExternalGrants() {
		for _, g := range s.external.Grants {
			if g.Item == id && count <= math.MaxInt32/g.Amount {
				return g.To, count * g.Amount, true
			}
		}
	}
	return "", 0, false
}
