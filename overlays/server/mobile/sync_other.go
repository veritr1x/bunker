//go:build !unix

package mobile

// Files are synced as they close on these platforms.
func syncStorage(_ string) error { return nil }
