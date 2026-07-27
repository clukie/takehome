#!/usr/bin/env python3
"""Wall-first rectangle placement solver for the take-home problem."""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.validation import make_valid


EPS = 1e-6
DEFAULT_GRID = 100.0
DEFAULT_DOOR_BUFFER = 10.0
FRIDGE_OPEN_EDGE_BUFFER = 50.0
DEFAULT_MAX_CANDIDATES = 300


@dataclass(frozen=True)
class Item:
    name: str
    length: float
    width: float
    kind: str


@dataclass(frozen=True)
class Candidate:
    item: Item
    center: tuple[float, float]
    angle: float
    polygon: Polygon
    open_zone: Polygon | None
    wall_index: int
    wall_distance: float


@dataclass(frozen=True)
class Placement:
    item: Item
    center: tuple[float, float]
    angle: float
    polygon: Polygon
    open_zone: Polygon | None


def item_kind(name: str) -> str:
    if name == "fridge" or name.startswith("fridge"):
        return "fridge"
    if name.startswith("overShelf"):
        return "overShelf"
    if name.startswith("shelf"):
        return "shelf"
    if name.startswith("iceMaker"):
        return "iceMaker"
    return name.split("-", 1)[0]


def normalize_angle(angle: float) -> float:
    value = angle % 360.0
    if value >= 180.0:
        value -= 360.0
    return round(value, 4)


def clean_polygon(points: list[list[float]]) -> Polygon:
    polygon = Polygon(points)
    if not polygon.is_valid:
        polygon = make_valid(polygon)
    if polygon.geom_type != "Polygon":
        polygon = polygon.convex_hull
    return polygon


def rectangle_at(center: tuple[float, float], length: float, width: float, angle: float) -> Polygon:
    cx, cy = center
    rect = box(-length / 2.0, -width / 2.0, length / 2.0, width / 2.0)
    rect = affinity.rotate(rect, angle, origin=(0.0, 0.0), use_radians=False)
    return affinity.translate(rect, cx, cy)


def fridge_open_zone(
    center: tuple[float, float],
    length: float,
    width: float,
    angle: float,
    depth: float = FRIDGE_OPEN_EDGE_BUFFER,
) -> Polygon:
    """Reserve a narrow strip in front of the fridge's length side."""
    cx, cy = center
    theta = math.radians(angle)
    ux, uy = math.cos(theta), math.sin(theta)
    nx, ny = -uy, ux
    p1 = (cx - ux * length / 2.0 + nx * width / 2.0, cy - uy * length / 2.0 + ny * width / 2.0)
    p2 = (cx + ux * length / 2.0 + nx * width / 2.0, cy + uy * length / 2.0 + ny * width / 2.0)
    p3 = (p2[0] + nx * depth, p2[1] + ny * depth)
    p4 = (p1[0] + nx * depth, p1[1] + ny * depth)
    return Polygon([p1, p2, p3, p4])


def inward_normal(room: Polygon, p1: tuple[float, float], p2: tuple[float, float]) -> tuple[float, float]:
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length <= EPS:
        return (0.0, 0.0)

    left = (-dy / length, dx / length)
    mid = ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0)
    probe = (mid[0] + left[0], mid[1] + left[1])
    if room.buffer(EPS).covers(Point(probe)):
        return left
    return (-left[0], -left[1])


def door_forbidden_area(room: Polygon, door: list[list[float]], is_open_inward: bool) -> Polygon:
    p1 = tuple(door[0])
    p2 = tuple(door[1])
    door_line = LineString([p1, p2])
    keepout = door_line.buffer(DEFAULT_DOOR_BUFFER, cap_style="flat")

    if is_open_inward:
        n = inward_normal(room, p1, p2)
        width = door_line.length
        swing = Polygon(
            [
                p1,
                p2,
                (p2[0] + n[0] * width, p2[1] + n[1] * width),
                (p1[0] + n[0] * width, p1[1] + n[1] * width),
            ]
        )
        keepout = keepout.union(swing)

    return keepout.intersection(room.buffer(DEFAULT_DOOR_BUFFER))


def polygon_fits(room: Polygon, polygon: Polygon, forbidden: Polygon) -> bool:
    if not room.buffer(EPS).covers(polygon):
        return False
    if not forbidden.is_empty and polygon.intersection(forbidden).area > EPS:
        return False
    return True


def wall_edges(boundary: list[list[float]]) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    edges = []
    for start, end in zip(boundary, boundary[1:]):
        p1 = tuple(start)
        p2 = tuple(end)
        if math.dist(p1, p2) > EPS:
            edges.append((p1, p2))
    return edges


def candidate_angles(
    wall_angle: float,
    wall_direction: tuple[float, float],
    inward: tuple[float, float],
    item: Item,
) -> list[tuple[float, float, float]]:
    ux, uy = wall_direction
    nx, ny = inward

    angle_parallel = wall_angle
    local_y = (-math.sin(math.radians(angle_parallel)), math.cos(math.radians(angle_parallel)))
    if local_y[0] * nx + local_y[1] * ny < 0:
        angle_parallel += 180.0

    angle_perpendicular = math.degrees(math.atan2(ny, nx))
    local_y = (-math.sin(math.radians(angle_perpendicular)), math.cos(math.radians(angle_perpendicular)))
    if abs(local_y[0] * ux + local_y[1] * uy) < 0.5:
        angle_perpendicular += 180.0

    return [
        (normalize_angle(angle_parallel), item.length, item.width),
        (normalize_angle(angle_perpendicular), item.width, item.length),
    ]


def generate_wall_candidates(
    room: Polygon,
    boundary: list[list[float]],
    forbidden: Polygon,
    item: Item,
    grid: float,
) -> list[Candidate]:
    candidates: list[Candidate] = []

    for wall_index, (p1, p2) in enumerate(wall_edges(boundary)):
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        wall_length = math.hypot(dx, dy)
        ux, uy = dx / wall_length, dy / wall_length
        nx, ny = inward_normal(room, p1, p2)
        wall_angle = math.degrees(math.atan2(uy, ux))

        for angle, along, depth in candidate_angles(wall_angle, (ux, uy), (nx, ny), item):
            if wall_length + EPS < along:
                continue

            stop = wall_length - along / 2.0
            positions = [along / 2.0, stop]
            s = along / 2.0
            while s <= stop + EPS:
                positions.append(s)
                s += grid

            for pos in sorted(set(round(value, 6) for value in positions)):
                center = (
                    p1[0] + ux * pos + nx * (depth / 2.0 + EPS),
                    p1[1] + uy * pos + ny * (depth / 2.0 + EPS),
                )
                poly = rectangle_at(center, item.length, item.width, angle)
                if not polygon_fits(room, poly, forbidden):
                    continue

                open_zone = None
                if item.kind == "fridge":
                    open_zone = fridge_open_zone(center, item.length, item.width, angle)
                    if not forbidden.is_empty and open_zone.intersection(forbidden).area > EPS:
                        continue

                candidates.append(
                    Candidate(
                        item=item,
                        center=center,
                        angle=angle,
                        polygon=poly,
                        open_zone=open_zone,
                        wall_index=wall_index,
                        wall_distance=0.0,
                    )
                )

    candidates.sort(key=lambda c: (c.wall_distance, c.wall_index, c.center[0], c.center[1], c.angle))
    return candidates


def room_angles(boundary: list[list[float]]) -> list[float]:
    angles: list[float] = []
    for p1, p2 in wall_edges(boundary):
        angle = normalize_angle(math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0])))
        for candidate in (angle, normalize_angle(angle + 90.0)):
            if all(abs(normalize_angle(candidate - existing)) > 1.0 for existing in angles):
                angles.append(candidate)
    return angles


def generate_interior_candidates(
    room: Polygon,
    boundary: list[list[float]],
    forbidden: Polygon,
    item: Item,
    grid: float,
    max_candidates: int,
) -> list[Candidate]:
    minx, miny, maxx, maxy = room.bounds
    candidates: list[Candidate] = []
    angles = room_angles(boundary)
    x = minx
    while x <= maxx + EPS:
        y = miny
        while y <= maxy + EPS:
            center = (x, y)
            for angle in angles:
                poly = rectangle_at(center, item.length, item.width, angle)
                if not polygon_fits(room, poly, forbidden):
                    continue

                open_zone = None
                if item.kind == "fridge":
                    open_zone = fridge_open_zone(center, item.length, item.width, angle)
                    if not forbidden.is_empty and open_zone.intersection(forbidden).area > EPS:
                        continue

                candidates.append(
                    Candidate(
                        item=item,
                        center=center,
                        angle=angle,
                        polygon=poly,
                        open_zone=open_zone,
                        wall_index=9999,
                        wall_distance=poly.distance(room.boundary),
                    )
                )
            y += grid
        x += grid

    candidates.sort(key=lambda c: (c.wall_distance, c.center[0], c.center[1], c.angle))
    return candidates[:max_candidates]


def dedupe_candidates(candidates: list[Candidate]) -> list[Candidate]:
    seen = set()
    result = []
    for candidate in candidates:
        key = (round(candidate.center[0], 3), round(candidate.center[1], 3), round(candidate.angle, 3))
        if key in seen:
            continue
        seen.add(key)
        result.append(candidate)
    return result


def overlaps_area(a: Polygon, b: Polygon) -> bool:
    ax1, ay1, ax2, ay2 = a.bounds
    bx1, by1, bx2, by2 = b.bounds
    if ax2 <= bx1 + EPS or bx2 <= ax1 + EPS or ay2 <= by1 + EPS or by2 <= ay1 + EPS:
        return False
    return a.intersection(b).area > EPS


def can_place(candidate: Candidate, placed: list[Placement]) -> bool:
    for existing in placed:
        if overlaps_area(candidate.polygon, existing.polygon):
            return False
        if existing.open_zone is not None and overlaps_area(candidate.polygon, existing.open_zone):
            return False
        if candidate.open_zone is not None:
            if overlaps_area(candidate.open_zone, existing.polygon):
                return False
            if existing.open_zone is not None and overlaps_area(candidate.open_zone, existing.open_zone):
                return False
    return True


def item_area(data: dict[str, Any], name: str) -> float:
    length, width = data["algoToPlace"][name]
    return float(length) * float(width)


def solve_layout(
    data: dict[str, Any],
    grid: float = DEFAULT_GRID,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
) -> dict[str, Any]:
    boundary = data["boundary"]
    room = clean_polygon(boundary)
    forbidden = door_forbidden_area(room, data["door"], bool(data.get("isOpenInward", False)))

    items = [
        Item(name=name, length=float(size[0]), width=float(size[1]), kind=item_kind(name))
        for name, size in data["algoToPlace"].items()
    ]
    items.sort(key=lambda item: (item.kind != "fridge", -(item.length * item.width), item.name))

    candidates_by_name = {}
    for item in items:
        wall_candidates = generate_wall_candidates(room, boundary, forbidden, item, grid)
        interior_candidates = generate_interior_candidates(
            room,
            boundary,
            forbidden,
            item,
            grid,
            max_candidates=max(0, max_candidates - len(wall_candidates)),
        )
        candidates_by_name[item.name] = dedupe_candidates(wall_candidates + interior_candidates)

    if any(not candidates for candidates in candidates_by_name.values()):
        return {
            "feasible": False,
            "reason": "at least one item has no valid candidate",
            "candidateCounts": {name: len(candidates) for name, candidates in candidates_by_name.items()},
            "placements": {},
        }

    item_by_name = {item.name: item for item in items}
    ordered_names = sorted(
        (item.name for item in items),
        key=lambda name: (len(candidates_by_name[name]), -item_area(data, name), name),
    )
    placed: list[Placement] = []

    def search(index: int = 0) -> bool:
        if index == len(ordered_names):
            return True

        name = ordered_names[index]
        item = item_by_name[name]

        for candidate in candidates_by_name[name]:
            if not can_place(candidate, placed):
                continue
            placed.append(
                Placement(
                    item=item,
                    center=candidate.center,
                    angle=candidate.angle,
                    polygon=candidate.polygon,
                    open_zone=candidate.open_zone,
                )
            )
            if search(index + 1):
                return True
            placed.pop()
        return False

    feasible = search()
    if not feasible:
        return {
            "feasible": False,
            "reason": "no non-overlapping combination found",
            "candidateCounts": {name: len(candidates) for name, candidates in candidates_by_name.items()},
            "placements": {},
        }

    placements = {
        p.item.name: {
            "center": [round(p.center[0], 4), round(p.center[1], 4)],
            "rotation": normalize_angle(p.angle),
        }
        for p in placed
    }
    return {
        "feasible": True,
        "placements": placements,
        "candidateCounts": {name: len(candidates) for name, candidates in candidates_by_name.items()},
    }


def validate_solution(data: dict[str, Any], result: dict[str, Any]) -> list[str]:
    if not result.get("feasible"):
        return ["solution is infeasible"]

    room = clean_polygon(data["boundary"])
    forbidden = door_forbidden_area(room, data["door"], bool(data.get("isOpenInward", False)))
    polygons: dict[str, Polygon] = {}
    open_zones: dict[str, Polygon] = {}

    for name, placement in result["placements"].items():
        length, width = data["algoToPlace"][name]
        center = tuple(placement["center"])
        angle = float(placement["rotation"])
        poly = rectangle_at(center, float(length), float(width), angle)
        if not polygon_fits(room, poly, forbidden):
            return [f"{name} is outside the room or intersects the door area"]
        polygons[name] = poly
        if item_kind(name) == "fridge":
            open_zones[name] = fridge_open_zone(center, float(length), float(width), angle)

    names = list(polygons)
    errors = []
    for i, left in enumerate(names):
        for right in names[i + 1 :]:
            if overlaps_area(polygons[left], polygons[right]):
                errors.append(f"{left} overlaps {right}")
            if left in open_zones and overlaps_area(open_zones[left], polygons[right]):
                errors.append(f"{right} blocks {left}'s opening side")
            if right in open_zones and overlaps_area(open_zones[right], polygons[left]):
                errors.append(f"{left} blocks {right}'s opening side")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Place rectangular objects inside a polygonal room.")
    parser.add_argument("input", type=Path, help="Path to input JSON.")
    parser.add_argument("--grid", type=float, default=DEFAULT_GRID, help="Candidate sampling step.")
    parser.add_argument("--max-candidates", type=int, default=DEFAULT_MAX_CANDIDATES, help="Candidate cap per item.")
    parser.add_argument("--check", action="store_true", help="Validate the generated solution before printing.")
    args = parser.parse_args()

    data = json.loads(args.input.read_text(encoding="utf-8"))
    result = solve_layout(data, grid=args.grid, max_candidates=args.max_candidates)

    if args.check and result.get("feasible"):
        errors = validate_solution(data, result)
        result["valid"] = not errors
        if errors:
            result["validationErrors"] = errors

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("feasible") else 1


if __name__ == "__main__":
    raise SystemExit(main())
