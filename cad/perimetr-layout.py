"""Perimetr v0.1 — geometric packaging model. All dimensions in mm.

Install CadQuery, then run: python perimetr-layout.py --diameter 270
Z is along the beam. +Y is toward the central module. X is transverse.
"""

import argparse
import math
from pathlib import Path

import cadquery as cq


WHEEL_RADIUS = 25
WHEEL_WIDTH = 22
WHEELBASE = 120
CONTACT_ANGLE = 120
HINGE_ANGLE = 38
OPEN_ANGLE = 42
RAIL_INNER = 206
RAIL_OUTER = 218
RAIL_THICKNESS = 12

RAIL = (0.12, 0.29, 0.43)
HOUSING = (0.20, 0.42, 0.57)
WHEEL = (0.17, 0.22, 0.25)
METAL = (0.63, 0.70, 0.74)
INTERFACE = (0.89, 0.46, 0.17)
SENSOR = (0.12, 0.59, 0.54)


def polar(radius, angle):
    angle = math.radians(angle)
    return radius * math.sin(angle), radius * math.cos(angle)


def arc_band(inner, outer, start, end, depth, z=0):
    mid = (start + end) / 2
    section = (cq.Workplane("XY").moveTo(*polar(outer, start))
               .threePointArc(polar(outer, mid), polar(outer, end))
               .lineTo(*polar(inner, end))
               .threePointArc(polar(inner, mid), polar(inner, start))
               .close())
    return section.extrude(depth).val().translate((0, 0, z - depth / 2))


def box(width, y0, y1, length, x=0, z=0):
    return cq.Solid.makeBox(width, y1 - y0, length,
                           cq.Vector(x - width / 2, y0, z - length / 2))


def tube(diameter, length=440):
    return cq.Solid.makeCylinder(diameter / 2, length,
                                 cq.Vector(0, 0, -length / 2))


def wheel_station(radius, angle, z):
    """Wheel, shaft and fork envelopes in a radial adjustment cassette."""
    axle_y = radius + WHEEL_RADIUS
    wheel_start = cq.Vector(-WHEEL_WIDTH / 2, axle_y, z)
    direction = cq.Vector(1, 0, 0)
    tire = cq.Solid.makeCylinder(WHEEL_RADIUS, WHEEL_WIDTH, wheel_start, direction)
    bore = cq.Solid.makeCylinder(4, WHEEL_WIDTH, wheel_start, direction)
    axle = cq.Solid.makeCylinder(4, 36, cq.Vector(-18, axle_y, z), direction)
    fork_left = box(6, axle_y - 6, RAIL_INNER, 14, x=-14, z=z)
    fork_right = box(6, axle_y - 6, RAIL_INNER, 14, x=14, z=z)
    fork = fork_left.fuse(fork_right, box(34, axle_y + 26, RAIL_INNER, 14, z=z))
    return [
        ("wheel", tire.cut(bore).rotate((0, 0, 0), (0, 0, 1), -angle), WHEEL),
        ("axle", axle.rotate((0, 0, 0), (0, 0, 1), -angle), METAL),
        ("fork_envelope", fork.rotate((0, 0, 0), (0, 0, 1), -angle), METAL),
    ]


def main_hoop(diameter, opened=False):
    radius = diameter / 2
    parts = [
        ("electronics_battery_envelope", box(125, 217, 263, 200), HOUSING),
        ("transfer_mount_envelope", box(62, 263, 275, 42, z=45), INTERFACE),
        ("sensor_envelope", box(44, radius + 6, radius + 29, 42), SENSOR),
        ("sensor_support", box(20, radius + 29, 217, 24), METAL),
    ]
    sectors = [("center", -36, 36, 0), ("right", 40, 120, 120),
               ("left", -120, -40, -120)]
    for name, start, end, angle in sectors:
        module = []
        for row, z in (("rear", -WHEELBASE / 2), ("front", WHEELBASE / 2)):
            module.append((f"{row}_rail", arc_band(
                RAIL_INNER, RAIL_OUTER, start, end, RAIL_THICKNESS, z), RAIL))
            module.extend((f"{row}_{part}", shape, color)
                          for part, shape, color in wheel_station(radius, angle, z))
        if angle:
            sign = 1 if angle > 0 else -1
            mid = 84 * sign
            module.append(("bridge", arc_band(RAIL_INNER, RAIL_OUTER,
                                               mid - 6, mid + 6, WHEELBASE), HOUSING))
            hx, hy = polar(212, HINGE_ANGLE * sign)
            if opened:
                module = [(part, shape.rotate((hx, hy, 0), (hx, hy, 1),
                                               sign * OPEN_ANGLE), color)
                          for part, shape, color in module]
            for row, z in (("rear", -60), ("front", 60)):
                pin = cq.Solid.makeCylinder(8, 16, cq.Vector(hx, hy, z - 8))
                parts.append((f"{name}_{row}_hinge", pin, INTERFACE))
        parts.extend((f"{name}_{part}", shape, color) for part, shape, color in module)
    return parts


def transfer_clamp(diameter):
    """Separate conceptual head. Its folding and linkage are design variables."""
    radius = diameter / 2
    parts = [("transfer_head_interface", box(54, 181, 199, 54), INTERFACE)]
    for row, z in (("rear", -35), ("front", 35)):
        for sector, start, end in (("center", -36, 36), ("right", 40, 120),
                                   ("left", -120, -40)):
            parts.append((f"{row}_{sector}_rail",
                          arc_band(170, 182, start, end, 10, z), RAIL))
    for name, angle in (("center", 0), ("right", CONTACT_ANGLE),
                        ("left", -CONTACT_ANGLE)):
        pad_start = max(-120, angle - 6)
        pad_end = min(120, angle + 6)
        parts.append((f"{name}_pad_envelope",
                      arc_band(radius, 171, pad_start, pad_end, 80), SENSOR))
    for side, angle in (("left", -38), ("right", 38)):
        x, y = polar(176, angle)
        for row, z in (("rear", -35), ("front", 35)):
            pin = cq.Solid.makeCylinder(7, 12, cq.Vector(x, y, z - 6))
            parts.append((f"{side}_{row}_hinge", pin, INTERFACE))
    return parts


def export_step(parts, path):
    assembly = cq.Assembly(name=path.stem)
    for name, shape, rgb in parts:
        assembly.add(shape, name=name, color=cq.Color(*rgb))
    assembly.export(str(path))


def bounds(parts):
    compound = cq.Compound.makeCompound([shape for _, shape, _ in parts])
    return compound.BoundingBox()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--diameter", type=float, default=270, choices=range(240, 301))
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    diameter_label = f"{args.diameter:g}"
    for suffix, parts in [
        ("hoop", main_hoop(args.diameter)),
        ("hoop-open", main_hoop(args.diameter, opened=True)),
        ("transfer-clamp", transfer_clamp(args.diameter)),
    ]:
        b = bounds(parts)
        print(f"{suffix}: {b.zlen:.1f} x {b.xlen:.1f} x {b.ylen:.1f} mm (Z x X x Y)")
        export_step(parts, args.out / f"perimetr-{suffix}-D{diameter_label}.step")


if __name__ == "__main__":
    main()
