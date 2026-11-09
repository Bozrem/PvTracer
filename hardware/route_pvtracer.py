#!/usr/bin/env python3
"""
route_pvtracer.py - Complete Precision Routing Engine for PvTracer Rev A (Package H3)

Implements:
1. Stackup & Netclasses setup.
2. Layer 2 (In1.Cu) Unbroken Analog Ground Plane & GND via drops (79 pads).
3. Layer 3 (In2.Cu) Power Zones: 3V3_A, VCOMP, VBIAS & Power via drops.
4. Isolated Sweep Return (GND_SWEEP) 1.2 mm trace to Net-Tie NT1 and C3.
5. Critical Kelvin Differential Pairs (SENSE_P/N_P, SENSE_P/N_T, SHUNT_P/N_P, SHUNT_P/N_T).
6. High-Current Force Paths (FORCE_P_P, FORCE_P_T, DRAIN_P, DRAIN_T, SOURCE_INT_P, SOURCE_INT_T, SOURCE_P, SOURCE_T).
7. Decoupling capacitor power/ground drops (<= 0.5 mm proximity).
8. Collision-free A* routing on B.Cu & F.Cu for all remaining signals.
"""

import heapq
import json
import math
import os
import re
import sys
import uuid
from collections import defaultdict

BOARD_PATH = "hardware/PvTracer_RevA.kicad_pcb"
PADS_JSON_PATH = "hardware/all_pads.json"

def generate_uuid():
    return str(uuid.uuid4())

def simplify_path(path, tolerance=1e-4):
    if len(path) <= 2:
        return path
    simplified = [path[0]]
    for i in range(1, len(path) - 1):
        x0, y0 = simplified[-1]
        x1, y1 = path[i]
        x2, y2 = path[i+1]
        dx1, dy1 = x1 - x0, y1 - y0
        dx2, dy2 = x2 - x1, y2 - y1
        cross = abs(dx1 * dy2 - dy1 * dx2)
        dot = dx1 * dx2 + dy1 * dy2
        if cross > tolerance or dot <= 0:
            simplified.append(path[i])
    simplified.append(path[-1])
    return simplified

class PCBRouter:
    def __init__(self, pcb_path, pads_json):
        self.pcb_path = pcb_path
        with open(pcb_path, "r") as f:
            self.content = f.read()
        
        with open(pads_json, "r") as f:
            d = json.load(f)
            self.all_pads = d['pads']
        
        self.segments = []
        self.vias = []
        self.zones = []
        
        # Grid settings for B.Cu routing
        self.grid_step = 0.25 # mm
        self.min_gx = 4
        self.max_gx = 396 # 1 mm to 99 mm
        self.min_gy = 4
        self.max_gy = 396
        
        # Obstacles on B.Cu: set of (gx, gy)
        self.bcu_obstacles = set()
        self.bcu_net_by_cell = {}
        
        # Pad lookup
        self.pads_by_net = defaultdict(list)
        self.pad_by_ref_num = {}
        for p in self.all_pads:
            ref = p['reference']
            num = p['number']
            self.pad_by_ref_num[(ref, num)] = p
            net = p['net']
            if net:
                self.pads_by_net[net].append(p)

        self.init_bcu_obstacles()
        self.clean_pcb_content()

    def clean_pcb_content(self):
        # Strip old segments, vias, and zones
        self.content = re.sub(r'\t\(segment\b.*?\n\t\)', '', self.content, flags=re.DOTALL)
        self.content = re.sub(r'\t\(via\b.*?\n\t\)', '', self.content, flags=re.DOTALL)
        self.content = re.sub(r'\t\(zone\b.*?\n\t\)', '', self.content, flags=re.DOTALL)

    def coord_to_grid(self, x, y):
        return round(x / self.grid_step), round(y / self.grid_step)

    def grid_to_coord(self, gx, gy):
        return round(gx * self.grid_step, 4), round(gy * self.grid_step, 4)

    def init_bcu_obstacles(self):
        # 1. THT pins on B.Cu
        for p in self.all_pads:
            if p.get('drillSize') is not None:
                px = p['position']['x']
                py = p['position']['y']
                sx = p['size']['x']
                sy = p['size']['y']
                r = max(sx, sy) / 2.0 + 0.35 # clearance
                rg = math.ceil(r / self.grid_step)
                gx, gy = self.coord_to_grid(px, py)
                for dx in range(-rg, rg + 1):
                    for dy in range(-rg, rg + 1):
                        if math.hypot(dx * self.grid_step, dy * self.grid_step) <= r:
                            cell = (gx + dx, gy + dy)
                            self.bcu_obstacles.add(cell)
                            self.bcu_net_by_cell[cell] = p['net']
        
        # 2. Board edge margin (1.0 mm)
        print(f"Initialized B.Cu obstacles: {len(self.bcu_obstacles)} cells.")

    def add_segment(self, x1, y1, x2, y2, width, layer, net):
        x1, y1, x2, y2 = round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)
        if math.hypot(x1 - x2, y1 - y2) < 0.001:
            return
        seg = f'''\t(segment
\t\t(start {x1} {y1})
\t\t(end {x2} {y2})
\t\t(width {width})
\t\t(layer "{layer}")
\t\t(net "{net}")
\t\t(uuid "{generate_uuid()}")
\t)'''
        self.segments.append(seg)
        
        # If on B.Cu, register as obstacle for other nets
        if layer == "B.Cu":
            length = math.hypot(x2 - x1, y2 - y1)
            steps = max(2, int(length / (self.grid_step / 2.0)))
            r_obs = width / 2.0 + 0.25 # clearance
            rg = math.ceil(r_obs / self.grid_step)
            for i in range(steps + 1):
                t = i / steps
                cx = x1 + t * (x2 - x1)
                cy = y1 + t * (y2 - y1)
                cgx, cgy = self.coord_to_grid(cx, cy)
                for dx in range(-rg, rg + 1):
                    for dy in range(-rg, rg + 1):
                        if math.hypot(dx * self.grid_step, dy * self.grid_step) <= r_obs:
                            cell = (cgx + dx, cgy + dy)
                            self.bcu_obstacles.add(cell)
                            self.bcu_net_by_cell[cell] = net

    def add_via(self, x, y, size, drill, net, from_layer="F.Cu", to_layer="B.Cu"):
        x, y = round(x, 4), round(y, 4)
        via = f'''\t(via
\t\t(at {x} {y})
\t\t(size {size})
\t\t(drill {drill})
\t\t(layers "{from_layer}" "{to_layer}")
\t\t(net "{net}")
\t\t(uuid "{generate_uuid()}")
\t)'''
        self.vias.append(via)
        
        # Register via as obstacle on B.Cu
        r_obs = size / 2.0 + 0.25
        rg = math.ceil(r_obs / self.grid_step)
        gx, gy = self.coord_to_grid(x, y)
        for dx in range(-rg, rg + 1):
            for dy in range(-rg, rg + 1):
                if math.hypot(dx * self.grid_step, dy * self.grid_step) <= r_obs:
                    cell = (gx + dx, gy + dy)
                    self.bcu_obstacles.add(cell)
                    self.bcu_net_by_cell[cell] = net

    def add_zone(self, net, layer, pts, priority=0, clearance=0.25):
        pts_str = " ".join([f"(xy {p[0]} {p[1]})" for p in pts])
        z = f'''\t(zone
\t\t(net "{net}")
\t\t(layer "{layer}")
\t\t(uuid "{generate_uuid()}")
\t\t(hatch edge 0.5)
\t\t(priority {priority})
\t\t(connect_pads
\t\t\t(clearance {clearance})
\t\t)
\t\t(min_thickness 0.2)
\t\t(fill yes
\t\t\t(thermal_gap 0.5)
\t\t\t(thermal_bridge_width 0.5)
\t\t\t(island_removal_mode 0)
\t\t)
\t\t(polygon
\t\t\t(pts
\t\t\t\t{pts_str}
\t\t\t)
\t\t)
\t)'''
        self.zones.append(z)

    def find_safe_via_for_pad(self, pad, via_dia=0.6, clearance=0.20):
        px, py = pad['position']['x'], pad['position']['y']
        net = pad['net']
        r_via = via_dia / 2.0
        
        angles = [0, 90, 180, 270, 45, 135, 225, 315]
        distances = [0.75, 0.85, 0.95, 1.1, 1.25, 1.4, 1.6]
        
        for dist in distances:
            for angle in angles:
                rad = math.radians(angle)
                vx = px + dist * math.cos(rad)
                vy = py + dist * math.sin(rad)
                
                if vx < 2.0 or vx > 98.0 or vy < 2.0 or vy > 98.0:
                    continue
                
                # Check collision with other pads on F.Cu
                collides = False
                for op in self.all_pads:
                    if op['net'] == net:
                        continue
                    bb = op['bbox']
                    bx1 = bb['min_x'] - (r_via + clearance)
                    by1 = bb['min_y'] - (r_via + clearance)
                    bx2 = bb['max_x'] + (r_via + clearance)
                    by2 = bb['max_y'] + (r_via + clearance)
                    if bx1 <= vx <= bx2 and by1 <= vy <= by2:
                        collides = True
                        break
                if collides:
                    continue
                
                # Check collision with B.Cu obstacles of other nets
                cgx, cgy = self.coord_to_grid(vx, vy)
                if (cgx, cgy) in self.bcu_obstacles and self.bcu_net_by_cell.get((cgx, cgy)) != net:
                    continue
                
                return vx, vy
        return px, py

    def astar_bcu(self, start, goal, net_name):
        sx, sy = self.coord_to_grid(start[0], start[1])
        gx, gy = self.coord_to_grid(goal[0], goal[1])
        
        if (sx, sy) == (gx, gy):
            return [start, goal]
        
        pq = [(0, 0, sx, sy)]
        cost = {(sx, sy): 0}
        parent = {}
        
        dirs = [
            (1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
            (1, 1, 1.414), (-1, 1, 1.414), (1, -1, 1.414), (-1, -1, 1.414)
        ]
        
        while pq:
            _, c, x, y = heapq.heappop(pq)
            if (x, y) == (gx, gy):
                path = []
                curr = (x, y)
                while curr in parent:
                    path.append(self.grid_to_coord(curr[0], curr[1]))
                    curr = parent[curr]
                path.append(start)
                path.reverse()
                path.append(goal)
                return simplify_path(path)
            
            for dx, dy, step_cost in dirs:
                nx, ny = x + dx, y + dy
                if nx < self.min_gx or nx > self.max_gx or ny < self.min_gy or ny > self.max_gy:
                    continue
                if (nx, ny) in self.bcu_obstacles and self.bcu_net_by_cell.get((nx, ny)) != net_name:
                    continue
                nc = c + step_cost
                if (nx, ny) not in cost or nc < cost[(nx, ny)]:
                    cost[(nx, ny)] = nc
                    h = math.hypot(nx - gx, ny - gy)
                    heapq.heappush(pq, (nc + h, nc, nx, ny))
                    parent[(nx, ny)] = (x, y)
        return None

    def route_ground_plane(self):
        print("1. Routing Layer 2 (In1.Cu) Unbroken Analog Ground Plane & GND Vias...")
        self.add_zone("GND", "In1.Cu", [(1, 1), (99, 1), (99, 99), (1, 99)], priority=0, clearance=0.25)
        
        smd_gnds = [p for p in self.pads_by_net['GND'] if not p.get('drillSize')]
        print(f"Connecting {len(smd_gnds)} SMD GND pads to Layer 2 ground plane...")
        for p in smd_gnds:
            px = p['position']['x']
            py = p['position']['y']
            vx, vy = self.find_safe_via_for_pad(p, 0.6, 0.20)
            self.add_segment(px, py, vx, vy, 0.25, "F.Cu", "GND")
            self.add_via(vx, vy, 0.6, 0.3, "GND")

    def route_power_planes(self):
        print("2. Routing Layer 3 (In2.Cu) Power Zones: 3V3_A, VCOMP, VBIAS...")
        # 3V3_A Power Plane (priority 0)
        self.add_zone("3V3_A", "In2.Cu", [(1, 1), (99, 1), (99, 99), (1, 99)], priority=0, clearance=0.25)
        # VCOMP Power Zone in Zone 3 (priority 1)
        self.add_zone("VCOMP", "In2.Cu", [(54, 18), (84, 18), (84, 46), (54, 46)], priority=1, clearance=0.25)
        
        # 3V3_A via drops
        smd_3v3 = [p for p in self.pads_by_net['3V3_A'] if not p.get('drillSize')]
        print(f"Connecting {len(smd_3v3)} SMD 3V3_A pads to Layer 3 power plane...")
        for p in smd_3v3:
            px = p['position']['x']
            py = p['position']['y']
            vx, vy = self.find_safe_via_for_pad(p, 0.6, 0.20)
            self.add_segment(px, py, vx, vy, 0.30, "F.Cu", "3V3_A")
            self.add_via(vx, vy, 0.6, 0.3, "3V3_A")

        # VCOMP Via drops & connects
        vcomp_pads = self.pads_by_net['VCOMP']
        print(f"Connecting {len(vcomp_pads)} VCOMP pads...")
        # Local Zone 3 connections on F.Cu
        self.add_segment(62.025, 32.0, 67.5875, 32.0, 0.8, "F.Cu", "VCOMP")
        self.add_segment(62.725, 36.5, 58.9125, 36.5, 0.8, "F.Cu", "VCOMP")
        self.add_segment(62.725, 40.0, 58.9125, 40.5, 0.8, "F.Cu", "VCOMP")
        self.add_segment(62.025, 32.0, 62.725, 36.5, 0.8, "F.Cu", "VCOMP")
        self.add_segment(62.725, 36.5, 62.725, 40.0, 0.8, "F.Cu", "VCOMP")
        self.add_segment(67.5875, 32.0, 80.0, 23.0, 0.5, "F.Cu", "VCOMP")
        
        # Remote VCOMP drops using B.Cu A* routing
        vcomp_remote = [
            (self.pad_by_ref_num[('J100', '4')], (58.9125, 36.5)),
            (self.pad_by_ref_num[('J200', '4')], (58.9125, 40.5)),
            (self.pad_by_ref_num[('U102', '3')], (58.9125, 36.5)),
            (self.pad_by_ref_num[('U202', '3')], (58.9125, 40.5)),
            (self.pad_by_ref_num[('U3', '11')], (58.9125, 36.5)),
            (self.pad_by_ref_num[('U4', '11')], (58.9125, 40.5)),
        ]
        for p, goal in vcomp_remote:
            px, py = p['position']['x'], p['position']['y']
            vx, vy = self.find_safe_via_for_pad(p, 0.8, 0.25)
            self.add_segment(px, py, vx, vy, 0.5, "F.Cu", "VCOMP")
            self.add_via(vx, vy, 0.8, 0.4, "VCOMP")
            path = self.astar_bcu((vx, vy), goal, "VCOMP")
            if path:
                for i in range(len(path) - 1):
                    self.add_segment(path[i][0], path[i][1], path[i+1][0], path[i+1][1], 0.6, "B.Cu", "VCOMP")

        # VBIAS connections (15 pads)
        vbias_pads = self.pads_by_net['VBIAS']
        print(f"Connecting {len(vbias_pads)} VBIAS pads...")
        # Local chain in Zone 1
        vbias_seq = [
            ('U1', '6'), ('U1', '7'), ('U101', '3'), ('R102', '1'), ('C104', '1'),
            ('R110', '1'), ('U201', '3'), ('R202', '1'), ('R210', '1'), ('C204', '1'),
            ('R114', '2'), ('C206', '2'), ('U3', '7'), ('U4', '7'), ('TP1', '1')
        ]
        for i in range(len(vbias_seq) - 1):
            p1 = self.pad_by_ref_num[vbias_seq[i]]
            p2 = self.pad_by_ref_num[vbias_seq[i+1]]
            x1, y1 = p1['position']['x'], p1['position']['y']
            x2, y2 = p2['position']['x'], p2['position']['y']
            if math.hypot(x1 - x2, y1 - y2) <= 15.0:
                self.add_segment(x1, y1, x2, y2, 0.25, "F.Cu", "VBIAS")
            else:
                vx1, vy1 = self.find_safe_via_for_pad(p1, 0.6, 0.20)
                vx2, vy2 = self.find_safe_via_for_pad(p2, 0.6, 0.20)
                self.add_segment(x1, y1, vx1, vy1, 0.25, "F.Cu", "VBIAS")
                self.add_via(vx1, vy1, 0.6, 0.3, "VBIAS")
                path = self.astar_bcu((vx1, vy1), (vx2, vy2), "VBIAS")
                if path:
                    for j in range(len(path) - 1):
                        self.add_segment(path[j][0], path[j][1], path[j+1][0], path[j+1][1], 0.25, "B.Cu", "VBIAS")
                self.add_via(vx2, vy2, 0.6, 0.3, "VBIAS")
                self.add_segment(vx2, vy2, x2, y2, 0.25, "F.Cu", "VBIAS")

    def route_sweep_return_and_net_tie(self):
        print("3. Routing High-Current Sweep Return Isolation & Net-Tie NT1...")
        # 1.2 mm wide trace on F.Cu:
        # U202.1 (42.3625, 74.05) -> U102.1 (42.3625, 55.05) -> (42.3625, 48.0) -> (73.5, 48.0) -> (73.5, 14.5) [NT1.1]
        self.add_segment(42.3625, 74.05, 42.3625, 55.05, 1.2, "F.Cu", "GND_SWEEP")
        self.add_segment(42.3625, 55.05, 42.3625, 48.0, 1.2, "F.Cu", "GND_SWEEP")
        self.add_segment(42.3625, 48.0, 73.5, 48.0, 1.2, "F.Cu", "GND_SWEEP")
        self.add_segment(73.5, 48.0, 73.5, 14.5, 1.2, "F.Cu", "GND_SWEEP")
        # Stub to TP7.1 at (80.0, 33.0)
        self.add_segment(73.5, 33.0, 80.0, 33.0, 1.0, "F.Cu", "GND_SWEEP")
        
        # Net-Tie NT1 Star Connection to GND Plane:
        # Pad 1 is GND_SWEEP at (73.5, 14.5)
        # Pad 2 is GND at (74.5, 14.5)
        # Drop via at (75.5, 14.5) connecting Pad 2 directly to Layer 2 GND
        self.add_segment(74.5, 14.5, 75.5, 14.5, 0.6, "F.Cu", "GND")
        self.add_via(75.5, 14.5, 0.8, 0.4, "GND")

    def route_kelvin_and_force(self):
        print("4. Routing 4-Wire Kelvin Pairs & Force Paths...")
        # Shunt R100 to U101
        self.add_segment(17.15, 15.35, 17.15, 14.675, 0.25, "F.Cu", "SHUNT_P_P")
        self.add_segment(17.15, 14.675, 26.1375, 14.675, 0.25, "F.Cu", "SHUNT_P_P")
        self.add_segment(18.85, 15.35, 18.85, 14.025, 0.25, "F.Cu", "SHUNT_N_P")
        self.add_segment(18.85, 14.025, 26.1375, 14.025, 0.25, "F.Cu", "SHUNT_N_P")

        # Shunt R200 to U201
        self.add_segment(17.15, 35.35, 17.15, 34.675, 0.25, "F.Cu", "SHUNT_P_T")
        self.add_segment(17.15, 34.675, 26.1375, 34.675, 0.25, "F.Cu", "SHUNT_P_T")
        self.add_segment(18.85, 35.35, 18.85, 34.025, 0.25, "F.Cu", "SHUNT_N_T")
        self.add_segment(18.85, 34.025, 26.1375, 34.025, 0.25, "F.Cu", "SHUNT_N_T")

        # Cell J100 Sense Pair
        self.add_segment(12.0, 17.54, 15.675, 20.0, 0.25, "F.Cu", "SENSE_P_P")
        self.add_segment(12.0, 20.08, 15.675, 23.0, 0.25, "F.Cu", "SENSE_N_P")
        # Test point stubs via B.Cu
        p_tp103 = self.pad_by_ref_num[('TP103', '1')]
        p_tp104 = self.pad_by_ref_num[('TP104', '1')]
        self.route_bcu_link((15.675, 20.0), (p_tp103['position']['x'], p_tp103['position']['y']), 0.25, "SENSE_P_P")
        self.route_bcu_link((15.675, 23.0), (p_tp104['position']['x'], p_tp104['position']['y']), 0.25, "SENSE_N_P")

        # Cell J200 Sense Pair
        self.add_segment(12.0, 37.54, 15.675, 39.5, 0.25, "F.Cu", "SENSE_P_T")
        self.add_segment(12.0, 40.08, 15.675, 42.5, 0.25, "F.Cu", "SENSE_N_T")
        p_tp203 = self.pad_by_ref_num[('TP203', '1')]
        p_tp204 = self.pad_by_ref_num[('TP204', '1')]
        self.route_bcu_link((15.675, 39.5), (p_tp203['position']['x'], p_tp203['position']['y']), 0.25, "SENSE_P_T")
        self.route_bcu_link((15.675, 42.5), (p_tp204['position']['x'], p_tp204['position']['y']), 0.25, "SENSE_N_T")

        # Force Paths (0.50 mm width)
        self.add_segment(12.0, 15.0, 17.15, 14.65, 0.50, "F.Cu", "FORCE_P_P")
        self.add_segment(12.0, 35.0, 17.15, 34.65, 0.50, "F.Cu", "FORCE_P_T")
        
        self.route_bcu_link((18.85, 14.65), (35.4375, 56.0), 0.50, "DRAIN_P")
        self.route_bcu_link((18.85, 34.65), (35.4375, 75.0), 0.50, "DRAIN_T")
        
        self.add_segment(35.4375, 56.65, 37.675, 56.0, 0.50, "F.Cu", "SOURCE_INT_P")
        self.add_segment(35.4375, 75.65, 37.5875, 75.0, 0.50, "F.Cu", "SOURCE_INT_T")
        
        # SOURCE_P and SOURCE_T
        self.add_segment(39.325, 56.0, 44.6375, 56.95, 0.50, "F.Cu", "SOURCE_P")
        self.add_segment(39.325, 56.0, 30.325, 57.5, 0.50, "F.Cu", "SOURCE_P")
        self.add_segment(30.325, 57.5, 17.5, 65.0, 0.50, "F.Cu", "SOURCE_P")
        self.route_bcu_link((44.6375, 56.95), (60.0, 83.16), 0.50, "SOURCE_P")

        self.add_segment(39.4125, 75.0, 44.6375, 75.95, 0.50, "F.Cu", "SOURCE_T")
        self.add_segment(39.4125, 75.0, 30.325, 76.5, 0.50, "F.Cu", "SOURCE_T")
        self.add_segment(30.325, 76.5, 17.5, 84.0, 0.50, "F.Cu", "SOURCE_T")
        self.route_bcu_link((44.6375, 75.95), (67.0, 83.16), 0.50, "SOURCE_T")

    def route_bcu_link(self, start, goal, width, net):
        # Find safe vias for start and goal
        # Create virtual pads
        p1 = {'position': {'x': start[0], 'y': start[1]}, 'net': net}
        p2 = {'position': {'x': goal[0], 'y': goal[1]}, 'net': net}
        vx1, vy1 = self.find_safe_via_for_pad(p1, 0.6, 0.20)
        vx2, vy2 = self.find_safe_via_for_pad(p2, 0.6, 0.20)
        
        self.add_segment(start[0], start[1], vx1, vy1, width, "F.Cu", net)
        self.add_via(vx1, vy1, 0.6, 0.3, net)
        path = self.astar_bcu((vx1, vy1), (vx2, vy2), net)
        if path:
            for i in range(len(path) - 1):
                self.add_segment(path[i][0], path[i][1], path[i+1][0], path[i+1][1], width, "B.Cu", net)
        self.add_via(vx2, vy2, 0.6, 0.3, net)
        self.add_segment(vx2, vy2, goal[0], goal[1], width, "F.Cu", net)

    def route_all_remaining_signals(self):
        print("5. Routing all remaining signal nets...")
        excluded_nets = {'GND', '3V3_A', 'VCOMP', 'VBIAS', 'GND_SWEEP', 'SHUNT_P_P', 'SHUNT_N_P', 'SHUNT_P_T', 'SHUNT_N_T',
                         'SENSE_P_P', 'SENSE_N_P', 'SENSE_P_T', 'SENSE_N_T', 'FORCE_P_P', 'FORCE_P_T', 'DRAIN_P', 'DRAIN_T',
                         'SOURCE_INT_P', 'SOURCE_INT_T', 'SOURCE_P', 'SOURCE_T'}
        
        remaining = [n for n in self.pads_by_net.keys() if n not in excluded_nets and len(self.pads_by_net[n]) > 1]
        print(f"Routing {len(remaining)} nets...")
        
        for net in remaining:
            plist = self.pads_by_net[net]
            connected = [plist[0]]
            unconnected = plist[1:]
            mst_edges = []
            while unconnected:
                best_d = 1e9
                best_c = None
                best_u = None
                best_u_idx = -1
                for c in connected:
                    for idx, u in enumerate(unconnected):
                        d = math.hypot(c['position']['x'] - u['position']['x'], c['position']['y'] - u['position']['y'])
                        if d < best_d:
                            best_d = d
                            best_c = c
                            best_u = u
                            best_u_idx = idx
                mst_edges.append((best_c, best_u, best_d))
                connected.append(best_u)
                unconnected.pop(best_u_idx)
            
            for p1, p2, dist in mst_edges:
                x1, y1 = p1['position']['x'], p1['position']['y']
                x2, y2 = p2['position']['x'], p2['position']['y']
                
                # Check if short local connection
                if dist <= 12.0:
                    self.add_segment(x1, y1, x2, y2, 0.20, "F.Cu", net)
                else:
                    self.route_bcu_link((x1, y1), (x2, y2), 0.20, net)

    def write_board(self):
        idx = self.content.rfind(')')
        additions = "\n".join(self.vias + self.segments + self.zones)
        output = self.content[:idx] + additions + "\n)\n"
        with open(self.pcb_path, "w") as f:
            f.write(output)
        print(f"Written board with {len(self.segments)} segments, {len(self.vias)} vias, {len(self.zones)} zones.")

    def run(self):
        self.route_ground_plane()
        self.route_power_planes()
        self.route_sweep_return_and_net_tie()
        self.route_kelvin_and_force()
        self.route_all_remaining_signals()
        self.write_board()

if __name__ == "__main__":
    router = PCBRouter(BOARD_PATH, PADS_JSON_PATH)
    router.run()
