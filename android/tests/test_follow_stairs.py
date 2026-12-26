"""The follow camera rests over a stair behind the character. Needs a host C compiler (cc)."""

import shutil
import subprocess
from pathlib import Path

import pytest

CPP = Path(__file__).resolve().parents[2] / "native"

# The camera looks along +z. Behind it: a tread 1.55 m up beyond z = -3.6, a riser that leans back 14 degrees, and
# level ground from -3.54 on. Casts straight down see it. The probe from the chest does not.
PROGRAM = """
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "camera/free_cam_pose.h"
#include "camera/external-follow.h"

static float stair(void *ctx, int kind, const float from[3], const float dir[3], float len, float nrm[3]) {
    (void)ctx;
    if (kind == AC_PROBE || dir[1] > -.9f) return -1;
    float z = from[2], h = from[1], n[3] = {0, 1, 0};
    if (z < -3.6f) h -= 1.55f;
    else if (z < -3.54f) { h -= 1.55f * (1 - (z + 3.6f) / .06f); n[1] = .25f; n[2] = .968f; }
    if (h < 0 || h > len) return -1;
    memcpy(nrm, n, sizeof n);
    return h;
}

int main(int argc, char **argv) {
    (void)argc;
    int rate = atoi(argv[1]);
    FreeCamPose p = {0};
    FreeCamAnchor her = {0};
    ExternalSticks pad = {0};
    ExternalFollow f = {0};
    ExternalPlayer c = external_read_player(NULL);
    c.inertia = 1; c.height = 170; c.distance = 380; c.pitch = 0;
    p.position[1] = 1.7f; p.position[2] = -3;
    float most = 0;
    for (int i = 0; i < 10 * rate; i++) {
        float was[3];
        memcpy(was, p.position, sizeof was);
        external_motion_step(&f, &p, &c, &her, 1.f / rate, pad, 0, 0, 0, stair, NULL);
        if (i >= 5 * rate) most = fmaxf(most, ac_len(was, p.position));
    }
    printf("%f", most);
    return 0;
}
"""


@pytest.mark.skipif(not shutil.which("cc"), reason="needs a C compiler")
@pytest.mark.parametrize("rate", [30, 60, 120])
def test_camera_rests_over_a_stair(tmp_path, rate):
    main, exe = tmp_path / "main.c", tmp_path / "stair"
    main.write_text(PROGRAM)
    cc = shutil.which("cc") or "cc"
    subprocess.run(  # noqa: S603 - fixed test command
        [cc, "-std=c11", "-Wall", "-Werror", "-I", str(CPP), "-o", str(exe), str(main), str(CPP / "camera/free_cam_pose.c"), "-lm"],
        check=True,
    )
    largest_step = subprocess.run(  # noqa: S603 - fixed test command
        [str(exe), str(rate)], check=True, capture_output=True, text=True
    ).stdout
    assert float(largest_step) < 0.02
