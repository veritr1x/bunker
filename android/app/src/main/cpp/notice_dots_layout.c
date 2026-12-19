#include "notice_dots_layout.h"

int notice_dots_first(int count, int active, int slots, int first) {
    if (slots <= 0 || count <= slots) return 0;
    if (active < 0) active = 0;
    if (active >= count) active = count - 1;
    if (first < 0) first = active - slots / 2;
    if (first > 0 && active < first + 1) first = active - 1;                          // one dot of the left still in view
    if (first + slots < count && active > first + slots - 2) first = active - slots + 2;  // and one of the right
    if (first < 0) first = 0;
    if (first > count - slots) first = count - slots;
    return first;
}

int notice_dots_slots(float width, float step) {
    if (!(width > 0) || !(step > 0)) return 0;
    int fit = (int)(width / step) + 1 - 2;  // dots on a row `width` long, less the two arrows
    return fit < 3 ? 3 : fit;
}
