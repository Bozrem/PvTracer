import json, math, re

with open('hardware/all_pads.json') as f:
    all_pads = json.load(f)['pads']

pad_map = {}
for p in all_pads:
    pad_map[(p['reference'], p['number'])] = p

def dist(p1, p2):
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1])

print(f"Loaded {len(all_pads)} pads successfully.")
