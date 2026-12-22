package org.veritr1x.bunker;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import java.io.File;
import java.util.Locale;

// The server process already has the game's texture decoder loaded. Leave
// small previews in the Android cache so Unity never has to load it too.
final class FilterPortraits {
    private static File image(Context context,int id) {
        return new File(context.getCacheDir(),"filter-faces/"+id+".png");
    }

    static Bitmap read(Context context,int id) {
        File f = image(context,id);
        return f.isFile() ? BitmapFactory.decodeFile(f.getPath()) : null;
    }

    static void prepare(Context context) {
        File base = new File(FilesStore.list(context).getParentFile(),"assetbundle/ui");
        if (!base.isDirectory()) return;
        org.json.JSONObject portraits = GameFilter.readTitles(context).optJSONObject("_portraits");
        if (portraits == null) return;
        java.util.Iterator<String> names = portraits.keys();
        while (names.hasNext()) {
            int id = portraits.optInt(names.next());
            // 2P has no standalone character icon. Use her costume portrait.
            String name = String.format(Locale.ROOT,"character%06d",id);
            String path = id==100001 ? "costume/ch001003/ch001003_standard"
                    : "character/"+name+"/"+name+"_standard";
            File source = new File(base,path+".assetbundle");
            File target = image(context,id);
            if (source.isFile() && (!target.isFile() || target.lastModified()<source.lastModified()))
                NativeBridge.texture(source.getPath(),target.getPath(),64);
        }
    }
}
