# -*- coding: utf-8 -*-
import struct, numpy as np, os
from collections import defaultdict
base = r"C:\Users\sergo\arduino\dosimeter\hardware\cad\exports"
for name in ["dosimeter_case_body.stl", "dosimeter_case_lid.stl", "dosimeter_tube_clamp.stl", "dosimeter_board_clamp_foot.stl", "dosimeter_battery_clamp_bar.stl"]:
    path = os.path.join(base, name)
    with open(path, "rb") as f:
        head = f.read(80); n = struct.unpack("<I", f.read(4))[0]
        data = np.frombuffer(f.read(), dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), count=n)
    tris = data["v"].astype(np.float64)
    verts = tris.reshape(-1, 3)
    mn = verts.min(0); mx = verts.max(0)
    # weld vertices for topology check
    key = np.round(verts, 4)
    uniq, inv = np.unique(key, axis=0, return_inverse=True)
    faces = inv.reshape(-1, 3)
    edges = defaultdict(int)
    for a, b, c in faces:
        for e in ((a, b), (b, c), (c, a)):
            edges[tuple(sorted(e))] += 1
    bad = sum(1 for v in edges.values() if v != 2)
    # signed volume
    v0 = tris[:, 0]; v1 = tris[:, 1]; v2 = tris[:, 2]
    vol = np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0
    # degenerate triangles
    area = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
    degen = int((area < 1e-9).sum())
    print("%s: tris=%d verts_welded=%d bbox=%s..%s size=%s volume=%.1f mm3 nonmanifold_edges=%d degenerate=%d size_bytes=%d" % (
        name, n, len(uniq), np.round(mn, 2), np.round(mx, 2), np.round(mx - mn, 2), vol, bad, degen, os.path.getsize(path)))
