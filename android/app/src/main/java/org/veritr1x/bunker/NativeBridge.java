package org.veritr1x.bunker;

public final class NativeBridge {
    static { System.loadLibrary("lunar"); }
    private NativeBridge() {}
    public static native String start(String dataDirectory, String assetDirectory);
    /** Instead of start: the game's and the pages' loopback ports piped to the same ports on a computer that runs bunker-server -listen (RemoteServer); "" or an error. */
    public static native String forward(String host);
    /** While forwarding: the computer's Display, Controller, day markers and language pack written where this device reads them; "" or an error. */
    public static native String sync(String toolsDirectory, String savesDirectory, String serverRoot);
    public static native void stop();
    /** The running game returns to its title screen on its next call (a change made beside it). */
    public static native void requestTitle();
    public static native String status();
    /** Shared, read-only launcher for a signed-in local player. Empty during setup. */
    public static native String launcherHome(String saves, String assets, String tools);
    public static native String checkDatabase(String directory);
    public static native String prepareBackup(String directory);
    /** Unpacks revision 0 from an open .7z or .zip; the descriptor stays owned by the caller. */
    public static native String importArchive(int fd, String stage);
    /** Unpacks revision 0 from a link to a .7z or .zip, downloading only what it needs; finished parts stay in stage for resuming. */
    public static native String importLink(String url, String stage);
    public static native String importProgress();
    /** One texture-pack request from Pod Programs (list, add, switch, remove) and its answer, both JSON (mobile.Packs). */
    public static native String packs(String assetDirectory, String request);
    /** Applies the build's port offset (see Ports) before start; "" or an error. */
    public static native String setPortOffset(int offset);
    /** {"game":8003,"assets":8080,"accounts":3000}, moved by the offset. */
    public static native String ports();
    /** {"ok":bool,"checks":[{"name","port","ok","detail"}]}: is this server reachable on every port? */
    public static native String selfTest();
    public static native void cancelImport();
    /** Also keeps the server log in this folder, between sessions; "" or an error. */
    public static native String setLogDir(String directory);
    /** Adds a line to the server log. */
    public static native void log(String line);
    /** Where the save snapshot before an update goes: Pod Programs' snapshots (tools/backups). */
    public static native String setBackupDir(String directory);
    /** Writes a zip of the saved logs and the device details to an open document. */
    public static native String exportLogs(String directory, int fd, String info);
    public static native String exportAppLogs(String directory, String files, String tools, int fd, String info);
    /** Whether a copy of a picked file (path), picked as name, is master data the server can load; "" or a message. */
    public static native String checkMaster(String path, String name);
    public static native String importSaves(String dataDirectory, String source);
    /** Writes the largest texture in an asset bundle to target as a PNG for the Archive, no side over maxSide (0: full size); "" or an error. */
    public static native String texture(String bundle, String target, int maxSide);
    /** Writes the first audio clip in an asset bundle to target as Ogg Vorbis for the Archive; "" or an error. */
    public static native String audio(String bundle, String target);
    /** Writes a costume folder (…/3d/actor/ch008001) as a .glb for the Archive's 3D viewer; "" or an error. */
    public static native String model(String actorFolder, String target);
    /** Writes an animation clip for that costume as three.js clip JSON; "" or an error. */
    public static native String motion(String clipBundle, String actorFolder, String target);
    /** Writes the story lines every event map in a folder plays, and who says them, as JSON for the Archive's index; "" or an error. */
    public static native String scenario(String eventMapFolder, String target);
    /** Writes what a world map bundle holds (how a chapter's map picture was taken, or a level's start points and obelisks) as JSON for the second screen's map; "" or an error. */
    public static native String worldMap(String bundle, String target);
    public static native String edit(String dataDirectory, String assetDirectory, String request);
}
