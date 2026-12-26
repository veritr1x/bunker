package mobile

import (
	"encoding/json"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"strings"
)

// This device's own Display and Controller settings, for Pod Programs on a
// Lunar Tear server. A phone or tablet keeps them in two small files in its
// Pod Programs folder (display.conf, controller.conf), which the game reads
// as it starts; its own programs that write them (android_display.py,
// android_controller.py) are not running while it plays on another server.
// These pages offer the same choices with the same values and leave every
// other line of a file as it is (the upscaler, the window, the scene's
// colours, the controller's bindings). A Windows or Linux player sets these
// in its launcher and gets no such page.

type deviceChoice struct {
	Value string `json:"value"`
	Label string `json:"label"`
}

type deviceSetting struct {
	Key     string         `json:"key"`
	Label   string         `json:"label"`
	Value   string         `json:"value"`
	Choices []deviceChoice `json:"choices"`
	// unwritten is a value the file leaves out, as the device's own program does.
	unwritten string
}

func choices(pairs ...string) []deviceChoice {
	out := make([]deviceChoice, 0, len(pairs)/2)
	for i := 0; i+1 < len(pairs); i += 2 {
		out = append(out, deviceChoice{pairs[i], pairs[i+1]})
	}
	return out
}

var (
	onOff   = choices("on", "On", "off", "Off")
	keepOr  = func(word string) []deviceChoice { return choices("off", "Keep the chosen rate", "on", word) }
	corners = choices("off", "Off", "top_left", "Top left", "top_right", "Top right", "bottom_left", "Bottom left", "bottom_right", "Bottom right")
)

// deviceFiles lists each file's settings in the file's order; Value is the
// one used when the file has none.
var deviceFiles = map[string][]deviceSetting{
	"display": {
		{Key: "fps", Label: "Frame rate", Value: "30", Choices: choices("30", "30", "60", "60", "90", "90", "120", "120", "max", "The screen's highest", "1000", "Unlimited")},
		{Key: "resolution", Label: "Resolution", Value: "default", Choices: choices("540", "540p", "640", "640p", "default", "The game's own", "1080", "1080p", "1440", "1440p",
			"native", "The screen's own", "native150", "1.5 × the screen's own", "native200", "2 × the screen's own")},
		{Key: "screen", Label: "Screen area", Value: "full", Choices: choices("full", "The whole screen", "safe", "Clear of the camera and corners")},
		{Key: "textures", Label: "Textures", Value: "full", Choices: choices("full", "Full size", "half", "Half size", "quarter", "Quarter size")},
		{Key: "idle", Label: "When nothing moves", Value: "off", Choices: keepOr("Slow down to save power")},
		{Key: "heat", Label: "When the device gets hot", Value: "off", Choices: keepOr("Slow down to cool off")},
		{Key: "shadows", Label: "Shadows", Value: "on", Choices: onOff},
		{Key: "reflections", Label: "Reflections", Value: "on", Choices: onOff},
		{Key: "bloom", Label: "Bloom", Value: "on", Choices: onOff},
		{Key: "frame_stats", Label: "Frame rate card", Value: "off", Choices: corners, unwritten: "off"},
	},
	"controller": {
		{Key: "gamepad", Label: "Controller", Value: "on", Choices: onOff},
		{Key: "cursor_speed", Label: "Cursor speed", Value: "normal", Choices: choices("slow", "Slow", "normal", "Normal", "fast", "Fast")},
		{Key: "dead_zone", Label: "Stick dead zone", Value: "normal", Choices: choices("small", "Small", "normal", "Normal", "large", "Large")},
		{Key: "direct_buttons", Label: "Buttons press what is on screen", Value: "on", Choices: onOff},
		{Key: "walk_toggle", Label: "Walk with a press of the stick", Value: "on", Choices: onOff},
		{Key: "ring_fade", Label: "Fade the cursor ring", Value: "on", Choices: onOff},
		{Key: "native_movement", Label: "Move with the stick directly", Value: "on", Choices: onOff},
	},
}

// devicePhone says this device keeps its settings in those files.
var devicePhone = runtime.GOOS == "android" || runtime.GOOS == "ios"

// deviceFile is the path of one settings file, or "" when this device has none.
func deviceFile(name string) string {
	tools, _ := deviceTools.Load().(string)
	if !devicePhone || tools == "" || deviceFiles[name] == nil {
		return ""
	}
	return filepath.Join(tools, name+".conf")
}

func (s deviceSetting) allows(value string) bool {
	for _, c := range s.Choices {
		if c.Value == value {
			return true
		}
	}
	return false
}

// readDevice is the settings of one file as it stands, and its lines.
func readDevice(name, path string) ([]deviceSetting, []string) {
	var lines []string
	if data, err := os.ReadFile(path); err == nil {
		lines = strings.Split(strings.TrimRight(strings.ReplaceAll(string(data), "\r\n", "\n"), "\n"), "\n")
		if len(lines) == 1 && lines[0] == "" {
			lines = nil
		}
	}
	settings := append([]deviceSetting(nil), deviceFiles[name]...)
	for _, line := range lines {
		key, value, _ := strings.Cut(line, "=")
		key, value = strings.TrimSpace(key), strings.TrimSpace(value)
		for i := range settings {
			if settings[i].Key == key && settings[i].allows(value) {
				settings[i].Value = value
			}
		}
	}
	return settings, lines
}

// DeviceSettings lists one file's settings for its page:
// {"ok":true,"settings":[{"key","label","value","choices":[{"value","label"}]}]}.
func DeviceSettings(name string) string {
	path := deviceFile(name)
	if path == "" {
		return opError(fmt.Errorf("this device sets that in its launcher"))
	}
	settings, _ := readDevice(name, path)
	b, _ := json.Marshal(map[string]any{"ok": true, "settings": settings})
	return string(b)
}

// SetDevice writes the choices in q to one file. The file's own settings
// come first, in its order, then every other line it had.
func SetDevice(name string, q url.Values) string {
	path := deviceFile(name)
	if path == "" {
		return opError(fmt.Errorf("this device sets that in its launcher"))
	}
	settings, lines := readDevice(name, path)
	known := map[string]bool{}
	for i, s := range settings {
		known[s.Key] = true
		if !q.Has(s.Key) {
			continue
		}
		if !s.allows(q.Get(s.Key)) {
			return opError(fmt.Errorf("%s has no such choice", s.Label))
		}
		settings[i].Value = q.Get(s.Key)
	}
	var text strings.Builder
	for _, s := range settings {
		if s.unwritten == "" || s.Value != s.unwritten {
			fmt.Fprintf(&text, "%s=%s\n", s.Key, s.Value)
		}
	}
	for _, line := range lines {
		key, _, _ := strings.Cut(line, "=")
		if !known[strings.TrimSpace(key)] && strings.TrimSpace(line) != "" {
			text.WriteString(line + "\n")
		}
	}
	pending := path + ".tmp"
	if err := os.WriteFile(pending, []byte(text.String()), 0o644); err != nil {
		return opError(err)
	}
	if err := os.Rename(pending, path); err != nil {
		os.Remove(pending)
		return opError(err)
	}
	return DeviceSettings(name)
}
