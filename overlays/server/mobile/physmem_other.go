//go:build !linux && !darwin && !windows

package mobile

var physicalMemory = func() int64 { return 0 }
