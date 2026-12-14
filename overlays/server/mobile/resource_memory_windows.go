// Windows importer memory limits for both Bunker and the desktop builder.
package mobile

import (
	"unsafe"

	"golang.org/x/sys/windows"
)

// MEMORYSTATUSEX from the Windows SDK.
type memoryStatus struct {
	length, load                                                  uint32
	total, available                                              uint64
	pageFile, freePageFile, virtual, freeVirtual, extendedVirtual uint64
}

var memoryStatusEx = windows.NewLazySystemDLL("kernel32.dll").NewProc("GlobalMemoryStatusEx")

func systemMemory() memoryStatus {
	var status memoryStatus
	status.length = uint32(unsafe.Sizeof(status))
	if ok, _, _ := memoryStatusEx.Call(uintptr(unsafe.Pointer(&status))); ok == 0 {
		return memoryStatus{}
	}
	return status
}

var physicalMemory = func() int64 { return int64(systemMemory().total) }

func availableMemory() uint64 { return systemMemory().available }
