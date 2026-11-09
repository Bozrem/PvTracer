import json, math

with open('hardware/all_pads.json') as f:
    pads = json.load(f)['pads']

def pad_box(p):
    px, py = p['position']['x'], p['position']['y']
    s = p.get('size', {'x': 0.8, 'y': 0.8})
    sx, sy = s['x'] / 2.0, s['y'] / 2.0
    return px - sx, px + sx, py - sy, py + sy

# Check distance of SENSE_N_P Southeast segment from J100.4 (VCOMP)
# J100.4 is at (12.0, 22.62), size 1.7
vcomp_box = (12.0 - 0.85, 12.0 + 0.85, 22.62 - 0.85, 22.62 + 0.85)

# Segment: (12.0, 20.08) -> (13.5, 20.08) -> (15.675, 23.0)
def pt_dist_box(x, y, box):
    xmin, xmax, ymin, ymax = box
    dx = max(0.0, xmin - x, x - xmax)
    dy = max(0.0, ymin - y, y - ymax)
    return math.hypot(dx, dy)

d1 = pt_dist_box(13.5, 20.08, vcomp_box)
d2 = pt_dist_box(15.675, 23.0, vcomp_box)
print(f"Clearance to VCOMP pad: d1={d1-0.125:.3f} mm, d2={d2-0.125:.3f} mm")
