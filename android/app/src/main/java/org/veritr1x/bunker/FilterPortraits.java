package org.veritr1x.bunker;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import java.io.File;

// Bunker's shared server decodes the installed portraits before play.
final class FilterPortraits {
    static Bitmap read(Context context,int id) {
        File file = new File(FilesStore.data(context),"filter-faces/face-"+id+".png");
        return file.isFile() ? BitmapFactory.decodeFile(file.getPath()) : null;
    }
}
