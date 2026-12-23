package mobile

import (
	"path/filepath"

	"lunar-tear/server/mobile/unityasset"
)

// Texture writes the largest texture in an asset bundle to target as a PNG,
// for the Archive; maxSide > 0 shrinks it to fit. It returns "" or an error.
func Texture(bundle, target string, maxSide int) string {
	defer releaseMemorySoon()
	if err := unityasset.TextureToPNG(bundle, target, maxSide); err != nil {
		return err.Error()
	}
	return ""
}

// Audio writes the first clip as Ogg Vorbis, or PCM for clients requesting .wav.
func Audio(bundle, target string) string {
	defer releaseMemorySoon()
	if err := unityasset.AudioToFile(bundle, target, filepath.Ext(target) == ".wav"); err != nil {
		return err.Error()
	}
	return ""
}

// Model shares the existing native bridge for both figures and installed 3D stages.
// A stage written to a folder named "full" keeps its textures at their own size; to one named "sky", only its sky.
func Model(folder, target string) string {
	defer releaseMemorySoon()
	convert, limit := unityasset.CostumeToGLB, 1024
	parent := filepath.Dir(folder)
	if filepath.Base(parent) == "unique" && filepath.Base(filepath.Dir(parent)) == "background" {
		convert, limit = unityasset.EnvironmentToGLB, 512
		switch filepath.Base(filepath.Dir(target)) {
		case "full":
			limit = 0
		case "sky":
			convert, limit = unityasset.SkyToGLB, 0
		}
	}
	if err := convert(folder, target, unityasset.ModelOptions{MaxTexture: limit}); err != nil {
		return err.Error()
	}
	return ""
}

// Motion writes the animation in clipBundle, for the costume in actorFolder, to
// target as three.js clip JSON sampled at 30 frames a second. It returns "" or an error.
func Motion(clipBundle, actorFolder, target string) string {
	defer releaseMemorySoon()
	if err := unityasset.ClipToJSON(clipBundle, actorFolder, target, 30); err != nil {
		return err.Error()
	}
	return ""
}

// WorldMap writes what a world map bundle holds to target as JSON, for the second
// screen's map: how a chapter's map picture was taken, or a level's start points and
// obelisks. It returns "" or an error.
func WorldMap(bundle, target string) string {
	if err := unityasset.WorldMapToJSON(bundle, target); err != nil {
		return err.Error()
	}
	return ""
}

// Scenario writes, for the Archive's index, the story lines every event map in dir
// plays and who says them, as JSON to target. It returns "" or an error.
func Scenario(dir, target string) string {
	defer releaseMemorySoon()
	if err := unityasset.ScenarioToJSON(dir, target); err != nil {
		return err.Error()
	}
	return ""
}
