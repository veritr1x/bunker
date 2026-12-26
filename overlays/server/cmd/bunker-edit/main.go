// bunker-edit runs one Lunar Base save edit outside the app: Pod Programs ›
// Deck Builder's tests and desktop tools use it to build a staging save with
// the server's own grant and upgrade actions.
//
//	bunker-edit new-stage <path>     an empty save holding only player 1
//	bunker-edit < request.json       one action, as the Android bridge sends it
//	bunker-edit serve                fights requests, one a line, until input ends
//
// A request for fights ("action": "fights", internal/fightsim) needs no save:
// Deck Builder's bake and tests run their fights through it.
package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"

	"lunar-tear/server/internal/fightsim"
	"lunar-tear/server/internal/lunarbase"
)

func main() {
	if len(os.Args) == 3 && os.Args[1] == "new-stage" {
		if err := lunarbase.NewStage(os.Args[2]); err != nil {
			reply(false, err.Error())
		}
		reply(true, "")
	}
	if len(os.Args) == 2 && os.Args[1] == "serve" {
		serve()
	}
	raw, err := io.ReadAll(os.Stdin)
	if err != nil {
		reply(false, err.Error())
	}
	var out string
	if fightsim.IsRequest(raw) {
		out = fightsim.Answer(raw)
	} else {
		out = lunarbase.Execute(raw)
	}
	fmt.Println(out)
	var r struct {
		OK bool `json:"ok"`
	}
	if json.Unmarshal([]byte(out), &r) != nil || !r.OK {
		os.Exit(1)
	}
}

// serve answers fights requests until its input ends: one request a line,
// one reply a line. Any other request is refused, as it would need a save.
func serve() {
	in := bufio.NewReaderSize(os.Stdin, 1<<20)
	out := bufio.NewWriterSize(os.Stdout, 1<<20)
	for {
		raw, err := in.ReadBytes('\n')
		if len(bytes.TrimSpace(raw)) > 0 {
			if fightsim.IsRequest(raw) {
				out.WriteString(fightsim.Answer(raw))
			} else {
				out.WriteString(`{"ok":false,"error":"serve answers fights requests only"}`)
			}
			out.WriteByte('\n')
			if out.Flush() != nil {
				os.Exit(1)
			}
		}
		if err != nil {
			os.Exit(0)
		}
	}
}

func reply(ok bool, message string) {
	b, _ := json.Marshal(map[string]any{"ok": ok, "error": message})
	fmt.Println(string(b))
	if ok {
		os.Exit(0)
	}
	os.Exit(1)
}
