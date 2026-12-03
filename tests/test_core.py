"""Unit and MCP stdio protocol tests for reframe360 (no camera footage required)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from reframe360.core import CubeLUT, eval_keyframes, export_resolve_fusion, grade_ilog, rectilinear_rays
from reframe360.mcp_server import handle_message


def test_keyframes_smootherstep_and_pchip():
    kfs2 = [{"t": 0.0, "yaw": 170.0, "pitch": 0.0, "fov": 90.0}, {"t": 2.0, "yaw": -170.0, "pitch": 10.0, "fov": 70.0}]
    yaws, pitches, rolls, fovs = eval_keyframes(kfs2, np.array([0.0, 1.0, 2.0]))
    assert np.isclose(yaws[0], 170.0)
    assert np.isclose(yaws[1], 180.0)
    assert np.isclose(yaws[2], 190.0)
    assert np.isclose(pitches[1], 5.0)
    assert np.isclose(fovs[1], 80.0)
    assert np.allclose(rolls, 0.0)

    kfs3 = [
        {"t": 0.0, "yaw": 0.0, "pitch": 0.0, "fov": 85.0},
        {"t": 2.0, "yaw": 30.0, "pitch": 5.0, "fov": 80.0},
        {"t": 4.0, "yaw": 60.0, "pitch": 0.0, "fov": 75.0},
    ]
    y3, _, _, _ = eval_keyframes(kfs3, np.array([0.0, 2.0, 4.0]), smooth_sigma_s=0.2, fps=25.0)
    assert y3[0] < y3[1] < y3[2]


def test_rectilinear_rays_unit_norm():
    rays = rectilinear_rays(64, 36, yaw_deg=30.0, pitch_deg=-5.0, roll_deg=2.0, hfov_deg=80.0)
    assert rays.shape == (36, 64, 3)
    norms = np.linalg.norm(rays, axis=-1)
    assert np.allclose(norms, 1.0, atol=1e-6)


def test_cube_lut_identity_and_ilog_grade():
    with tempfile.TemporaryDirectory() as td:
        lut_path = Path(td) / "identity.cube"
        lines = ["LUT_3D_SIZE 2"]
        for b in (0.0, 1.0):
            for g in (0.0, 1.0):
                for r in (0.0, 1.0):
                    lines.append(f"{r:.4f} {g:.4f} {b:.4f}")
        lut_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        lut = CubeLUT(str(lut_path))
        img = np.array([[[10, 80, 200], [250, 120, 30]]], dtype=np.uint8)
        out = lut.apply_bgr(img)
        assert np.all(np.abs(out.astype(int) - img.astype(int)) <= 1)

        graded = grade_ilog(img)
        assert graded.shape == img.shape and graded.dtype == np.uint8


def test_export_resolve_fusion():
    with tempfile.TemporaryDirectory() as td:
        out_path = Path(td) / "move.setting"
        kfs = [{"t": 1.0, "yaw": 20.0, "pitch": -3.0, "fov": 84.0}, {"t": 5.0, "yaw": 60.0, "pitch": 2.0, "fov": 76.0}]
        res = export_resolve_fusion(kfs, str(out_path), fps=25.0, width=1920, height=1080)
        text = out_path.read_text(encoding="utf-8")
        assert res["keyframes"] == 2
        assert "Reframe360_Camera" in text
        assert "[0] = { 20.0000" in text
        assert "[100] = { 60.0000" in text


def test_mcp_protocol_in_process_and_stdio():
    init = handle_message(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}
    )
    assert init["result"]["protocolVersion"] == "2025-03-26"
    assert init["result"]["serverInfo"]["name"] == "reframe360"

    listed = handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    names = {t["name"] for t in listed["result"]["tools"]}
    assert names == {
        "inspect_clip_metadata",
        "inspect_sphere",
        "reframe_clip",
        "export_resolve_fusion",
        "inspect_cuts",
    }

    with tempfile.TemporaryDirectory() as td:
        out_path = str(Path(td) / "mcp.setting")
        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "export_resolve_fusion",
                    "arguments": {
                        "keyframes": [{"t": 0.0, "yaw": 0.0}, {"t": 2.0, "yaw": 45.0}],
                        "output_path": out_path,
                    },
                },
            },
        ]
        payload = "\n".join(json.dumps(m) for m in msgs) + "\n"
        proc = subprocess.run(
            [sys.executable, "-m", "reframe360.mcp_server"],
            input=payload,
            capture_output=True,
            text=True,
            check=True,
        )
        replies = [json.loads(line) for line in proc.stdout.strip().splitlines()]
        assert len(replies) == 3
        assert replies[0]["id"] == 1
        assert len(replies[1]["result"]["tools"]) == 5
        assert replies[2]["id"] == 3
        assert not replies[2]["result"].get("isError")
        assert Path(out_path).exists()


if __name__ == "__main__":
    test_keyframes_smootherstep_and_pchip()
    test_rectilinear_rays_unit_norm()
    test_cube_lut_identity_and_ilog_grade()
    test_export_resolve_fusion()
    test_mcp_protocol_in_process_and_stdio()
    print("All reframe360 tests passed.")


# --- X4 and vehicle-mount additions (x4-moto branch) ---

# Real X4 offset_v3 values (firmware v1.9.21); 56 tokens, tiles 8000 x 6000.
X4_MEI = (
    "2_1.948170_4604.810_4604.470_3991.410_3002.470_0.184_0.597_89.968_0.000000_0.000000_0.000000"
    "_0.68408024_-2.18392825_11.30251789_-22.39244270_0.00000000_-0.00347711_0.00521325_0.00690587"
    "_-0.00428765_0.00685640_-0.01160221_0.01457566_-0.01776129_16000_6000_71"
    "_1.948170_4558.820_4558.860_11983.400_3017.000_0.100_0.200_90.100_0.000000_0.000000_0.000000"
    "_0.68_-2.18_11.30_-22.39_0.0_-0.0034_0.0052_0.0069_-0.0042_0.0068_-0.0116_0.0145_-0.0177_16000_6000_71"
)


def test_x4_lens_centers_land_mid_image():
    from reframe360.insta360_meta import parse_mei_offset

    lenses = parse_mei_offset(X4_MEI, 832, 832)
    for L in lenses:
        assert abs(L.cx - 416) < 10, L.cx
        assert abs(L.cy - 416) < 10, L.cy


def test_square_tiles_unchanged():
    # X5/X6-style square tiles (ref_w == 2 * ref_h): lens 1 cx shifts by ref_h, lens 0 not at all.
    from reframe360.insta360_meta import parse_mei_offset

    sq = X4_MEI.replace("16000_6000", "12000_6000").replace("_3991.410_", "_2991.410_").replace("_11983.400_", "_8983.400_")
    lenses = parse_mei_offset(sq, 832, 832)
    scale = 832 / 6000
    assert np.isclose(lenses[0].cx, 2991.41 * scale)
    assert np.isclose(lenses[1].cx, (8983.4 - 6000) * scale)


def test_bike_mode_levels_a_tilted_mount_despite_vibration():
    from scipy.spatial.transform import Rotation

    from reframe360.core import _bike_fixed_orientation, _lowpass, _rot_align_to_y

    rng = np.random.default_rng(0)
    n = 20000  # 20 s at 1 kHz
    ts = np.arange(n) / 1000.0
    tilt = Rotation.from_euler("XZ", [25.0, -12.0], degrees=True)
    g_cam = tilt.apply([0.0, 1.0, 0.0])  # gravity seen by a tilted camera
    acc = g_cam + rng.normal(0.0, 3.0, (n, 3))  # heavy engine vibration
    acc_lp = _lowpass(acc, 1000.0, 2.0)
    quats = np.tile([0.0, 0.0, 0.0, 1.0], (n, 1))
    q = _bike_fixed_orientation(ts, quats, acc, acc_lp, shake_sigma_s=0.25)
    levelled = Rotation.from_quat(q[n // 2]).apply(g_cam)
    assert np.degrees(np.arccos(np.clip(levelled @ [0.0, 1.0, 0.0], -1, 1))) < 2.0
    ref = Rotation.from_matrix(_rot_align_to_y(g_cam)).apply(g_cam)
    assert np.allclose(ref, [0.0, 1.0, 0.0], atol=1e-6)


def test_unknown_mode_rejected():
    import pytest

    from reframe360.core import _flowstate_for_mode

    with pytest.raises(ValueError):
        _flowstate_for_mode(None, 30.0, 10, "sideways", 1.2, False)


def test_default_imu_offset_per_camera():
    from reframe360.core import default_imu_offset_ms

    assert default_imu_offset_ms("Insta360 X4") == -167.0
    assert default_imu_offset_ms("Insta360 X6") == 0.0


def test_dual_track_order_per_camera():
    from reframe360.core import dual_track_order

    assert dual_track_order("Insta360 X4") == (1, 0)
    assert dual_track_order("Insta360 X5") == (0, 1)


def test_x4_focal_scale_moves_seam_outward_only_for_x4():
    # The X4 correction pushes the 90 deg seam ray 8% further from the lens center; other layouts are untouched.
    import copy

    from reframe360.core import mei_project
    from reframe360.insta360_meta import parse_mei_offset

    def r90(L):
        u, v, _, _ = mei_project(np.array([1.0]), np.array([0.0]), np.array([0.0]), L, 10**6, 10**6)
        return float(np.hypot(u[0] - L.cx, v[0] - L.cy))

    x4 = parse_mei_offset(X4_MEI, 832, 832)[0]
    other = copy.deepcopy(x4)
    other.ref_w = 12000.0
    assert np.isclose(r90(x4) / r90(other), 1.08, rtol=1e-4)
