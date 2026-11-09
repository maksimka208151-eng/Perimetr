"""Perimetr v0.2 packaging study. Millimetres, Z along the balloon."""

import argparse
import importlib.util
import math
from pathlib import Path

import cadquery as cq


ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("layout", ROOT / "perimetr-layout.py")
layout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(layout)

SHELL = (0.20, 0.45, 0.61)
SIDE_SHELL = (0.22, 0.48, 0.63)
LID = (0.31, 0.60, 0.73)
BATTERY = (0.38, 0.47, 0.77)
PCB = (0.15, 0.58, 0.48)
AFE = (0.79, 0.44, 0.24)
DRIVE = (0.66, 0.72, 0.75)
WHEEL_SENSING = (0.81, 0.60, 0.25)


def box(width, y0, y1, length, x=0, z=0):
    return layout.box(width, y0, y1, length, x, z)


def rounded(width, y0, y1, length, corner):
    return cq.Workplane(obj=box(width, y0, y1, length)).edges("|Y").fillet(corner).val()


def case(width, y0, y1, length):
    wall = 3
    lid_bottom = y1 - wall
    tray = rounded(width, y0, lid_bottom, length, 6).cut(
        rounded(width - 2 * wall, y0 + wall, y1, length - 2 * wall, 3))
    return tray, rounded(width, lid_bottom, y1, length, 6)


def radial(parts, angle):
    return [(name, solid.rotate((0, 0, 0), (0, 0, 1), -angle), rgb)
            for name, solid, rgb in parts]


def central_components():
    # These are allocation volumes, including connector or service space.
    return [
        ("battery_2S_bay", box(45, 222, 245, 80, x=-32, z=-48), BATTERY),
        ("ultrasound_front_end_and_capture_bay", box(60, 222, 244, 75, x=25, z=-45), AFE),
        ("STM32_control_bay", box(30, 224, 239, 68, x=-36, z=47), PCB),
        ("ESP32_wifi_bay", box(34, 224, 239, 72, x=8, z=46), PCB),
        ("power_and_protection_bay", box(26, 222, 244, 48, x=43, z=43), AFE),
    ]


def sensor_cartridge(radius, name, mounting_y):
    # A compliant shoe surrounds the probe; the working face is 0.4 mm recessed.
    bore = cq.Solid.makeCylinder(9.1, 12, cq.Vector(0, radius - 1, 0), cq.Vector(0, 1, 0))
    half_angle = math.degrees(math.asin(12 / radius))
    shoe = layout.arc_band(radius, radius + 5, -half_angle, half_angle, 28).cut(bore)
    probe = cq.Solid.makeCylinder(9, 22, cq.Vector(0, radius + .4, 0), cq.Vector(0, 1, 0))
    carriage = box(18, radius + 22.4, mounting_y, 18)
    return [
        (name + "_conformal_shoe", shoe, layout.SENSOR),
        (name + "_SC5012_reserved_envelope", probe, DRIVE),
        (name + "_spring_carriage_envelope", carriage, layout.SENSOR),
    ]


def transfer_saddle():
    parts = []
    for side, x in (("left", -67), ("right", 67)):
        for row, z in (("rear", -60), ("front", 60)):
            parts.append((f"{side}_{row}_saddle_post", box(7, 204, 267, 12, x, z), DRIVE))
        parts.append((f"{side}_saddle_rail", box(7, 267, 273, 132, x=x), DRIVE))
    parts.append(("removable_saddle_bridge", box(142, 273, 281, 42, z=45), DRIVE))
    parts.append(("transfer_mount", box(62, 281, 287, 42, z=45), layout.INTERFACE))
    return parts


def side_pack(radius, side, sign, show_lids):
    tray, lid = case(54, 207, 242, 100)
    parts = [(side + "_housing_tray", tray, SIDE_SHELL)]
    if show_lids:
        parts.append((side + "_housing_lid", lid, LID))
    parts.append((side + "_D2F_travel_switch_bay",
                  box(16, 212, 225, 14, x=12, z=32), WHEEL_SENSING))
    parts.extend(sensor_cartridge(radius, side, 210))
    result = radial(parts, sign * 94)
    axle_y = radius + layout.WHEEL_RADIUS
    for row, z in (("rear", -60), ("front", 60)):
        # One motor per side wheel. The motor envelope is on the uphill side of the fork.
        motor = box(37, axle_y - 6, axle_y + 6, 12, x=-sign * 36.5, z=z)
        result.extend(radial([(f"{side}_{row}_N20_bay", motor, DRIVE)], sign * 120))
    encoder = box(5, axle_y - 10, axle_y + 10, 20, x=sign * 23, z=-60)
    result.extend(radial([(side + "_AS5600_board_bay", encoder, PCB)], sign * 120))
    return result


def packaged_hoop(diameter, show_lids=True):
    radius = diameter / 2
    removed = {"electronics_battery_envelope", "transfer_mount_envelope",
               "sensor_envelope", "sensor_support"}
    parts = [part for part in layout.main_hoop(diameter) if part[0] not in removed]
    tray, lid = case(125, 217, 271, 200)
    parts.extend([("center_housing_tray", tray, SHELL), *central_components()])
    if show_lids:
        parts.append(("center_housing_lid", lid, LID))
    parts.extend(transfer_saddle())
    parts.extend(sensor_cartridge(radius, "center", 217))
    parts.append(("center_rear_odometry_board_bay",
                  box(5, radius + 15, radius + 35, 20, x=23, z=-60), PCB))
    parts.extend(side_pack(radius, "left", -1, show_lids))
    parts.extend(side_pack(radius, "right", 1, show_lids))
    return parts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--diameter", type=int, default=270, choices=range(240, 301))
    parser.add_argument("--out", type=Path, default=ROOT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for suffix, lids in (("assembled", True), ("service-view", False)):
        parts = packaged_hoop(args.diameter, lids)
        bounds = layout.bounds(parts)
        print(f"{suffix}: {bounds.zlen:.2f} x {bounds.xlen:.2f} x {bounds.ylen:.2f} mm (Z x X x Y)")
        layout.export_step(parts, args.out / f"perimetr-v02-{suffix}-D{args.diameter}.step")


if __name__ == "__main__":
    main()
