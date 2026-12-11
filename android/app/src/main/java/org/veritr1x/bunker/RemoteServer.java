package org.veritr1x.bunker;

import android.content.Context;

/**
 * ⋮ Server: this device, or a computer that runs bunker-server -listen (and its Pod Programs with --listen), so one
 * player plays the same save from every device. With a computer named, Deploy forwards the loopback ports to it
 * (NativeBridge.forward) in place of starting the server here, and everything else talks to 127.0.0.1 as before:
 * the game, the server check, Pod Programs, the Archive and the second screen.
 */
final class RemoteServer {
    private RemoteServer() {}

    /** The computer's name or address, or "" for this device. */
    static String host(Context c) { return c.getSharedPreferences("launcher", Context.MODE_PRIVATE).getString("serverHost", ""); }

    static void host(Context c, String host) { c.getSharedPreferences("launcher", Context.MODE_PRIVATE).edit().putString("serverHost", host.trim()).apply(); }

    static boolean active(Context c) { return !host(c).isEmpty(); }

    /** The computer's Pod Programs (desktop_runtime.py --listen, 8090 plus the port offset), through the forwarder. */
    static String pages(Context c) { return "http://127.0.0.1:" + (8090 + Ports.offset(c)); }

    /** The computer's Archive, on the port after its Pod Programs. */
    static String archive(Context c) { return "http://127.0.0.1:" + (8091 + Ports.offset(c)); }
}
