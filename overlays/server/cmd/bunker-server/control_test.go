package main

import (
	"encoding/json"
	"net/http"
	"strings"
	"testing"
)

// The Archive and the second screen served from the computer convert the
// game's files through the server, as the phone bridge does; only with the token.
func TestControlConverters(t *testing.T) {
	url, e := serveControl("127.0.0.1:0", "a-token-of-sixteen", t.TempDir(), t.TempDir())
	target, _ := json.Marshal(t.TempDir() + "/out")
	if e != nil {
		t.Fatal(e)
	}
	post := func(path, token string) (int, map[string]any) {
		r, _ := http.NewRequest("POST", url+path, strings.NewReader(`{"bundle":"missing.assetbundle","actor":"missing","clip":"missing","target":`+string(target)+`}`))
		r.Header.Set("X-Bunker-Token", token)
		resp, e := http.DefaultClient.Do(r)
		if e != nil {
			t.Fatal(e)
		}
		defer resp.Body.Close()
		var answer map[string]any
		json.NewDecoder(resp.Body).Decode(&answer)
		return resp.StatusCode, answer
	}
	for _, path := range []string{"/audio", "/model", "/motion", "/worldmap"} {
		if code, answer := post(path, "a-token-of-sixteen"); code != 200 || answer["ok"] != false || answer["error"] == "" {
			t.Fatalf("%s: %d %v", path, code, answer)
		}
	}
	if code, answer := post("/scenario", "a-token-of-sixteen"); code != 200 || answer["ok"] == nil {
		t.Fatalf("/scenario: %d %v", code, answer)
	}
	if code, _ := post("/audio", "wrong"); code != http.StatusForbidden {
		t.Fatalf("without the token: %d", code)
	}
}
