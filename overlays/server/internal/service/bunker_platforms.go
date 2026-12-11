package service

import "net/http"

// RequestPlatform is the platform ("android" or "ios") an asset request is
// served for, by the rule the list and bundle handlers use: a computer's
// server picks that platform's translator by it (mobile/platforms.go).
func RequestPlatform(r *http.Request) string { return platformFromUserAgent(r) }
