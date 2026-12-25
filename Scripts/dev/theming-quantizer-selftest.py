#!/usr/bin/env python3
"""Compare the pruned k-means with an exhaustive one; run in the assigned VM."""
from collections import Counter
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python/src/theming'))
from lib import quantizer


def squared(a, b):
    return total((x - y) ** 2 for x, y in zip(a, b))


def exhaustive_nearest(point, previous, clusters):
    """Every cluster in index order; move only for a strictly smaller distance."""
    best, chosen = squared(point, clusters[previous]), previous
    for index, cluster in enumerate(clusters):
        if squared(point, cluster) < best:
            best, chosen = squared(point, cluster), index
    return chosen


def total(values):
    """Add in order. Python 3.12's sum() rounds floats differently."""
    result = 0.0
    for value in values:
        result += value
    return result


def initial_clusters(points, starting, size):
    """The starting colors, filled up with the same seeded choice of pixels."""
    clusters = [quantizer.rgb_to_lab(*rgb) for rgb in starting]
    chooser, chosen = quantizer._Random(0x42688), []
    while len(clusters) + len(chosen) < size:
        index = chooser.next_range(len(points))
        if index not in chosen:
            chosen.append(index)
    return clusters + [points[index] for index in chosen]


def reference(pixels, starting, size):
    """Weighted Lloyd iterations without pruning."""
    counts = Counter(pixels)
    points = {rgb: quantizer.rgb_to_lab(*rgb) for rgb in counts}
    clusters = initial_clusters(list(points.values()), starting, min(size, len(points)))
    assigned = {rgb: index % len(clusters) for index, rgb in enumerate(points)}
    for iteration in range(10):
        moved = {rgb: exhaustive_nearest(point, assigned[rgb], clusters) for rgb, point in points.items()}
        if moved == assigned and iteration:
            break
        assigned = moved
        for index in range(len(clusters)):
            members = [rgb for rgb in points if assigned[rgb] == index]
            weight = sum(counts[rgb] for rgb in members)
            clusters[index] = tuple(total(points[rgb][axis] * counts[rgb] for rgb in members) / weight
                                    for axis in range(3)) if weight else (0.0, 0.0, 0.0)
    result = Counter()
    for rgb, index in assigned.items():
        red, green, blue = quantizer.lab_to_rgb(*clusters[index])
        result[0xff000000 | red << 16 | green << 8 | blue] += counts[rgb]
    return dict(result)


def palette(seed, colors, pixels):
    source = random.Random(seed)
    choices = [tuple(source.randrange(256) for _ in range(3)) for _ in range(colors)]
    return choices + [source.choice(choices) for _ in range(pixels - colors)]


def starts(pixels, count):
    unique = list(dict.fromkeys(pixels))
    return unique[::max(1, len(unique) // count)][:count]


class QuantizerTests(unittest.TestCase):
    def test_candidate_keeps_its_own_cluster(self):
        clusters = [(0, 0, 0), (100, 0, 0), (10, 0, 0)]
        candidates = quantizer.build_cluster_candidates(clusters)
        self.assertEqual([index for _, index in candidates[0]], [0, 2, 1])
        self.assertEqual(quantizer.nearest_cluster((9, 0, 0), 0, clusters, candidates), 2)

    def test_ties_and_duplicates(self):
        clusters = [(0, 0, 0), (4, 0, 0), (0, 4, 0), (0, 0, 0)]
        candidates = quantizer.build_cluster_candidates(clusters)
        nearest = lambda point, previous: quantizer.nearest_cluster(point, previous, clusters, candidates)
        self.assertEqual(nearest((3, 3, 0), 0), 1)
        self.assertEqual(nearest((2, 0, 0), 0), 0)
        self.assertEqual(nearest((2, 0, 0), 1), 1)
        self.assertEqual(nearest((0, 0, 0), 3), 3)

    def test_random_points_match_exhaustive_search(self):
        source = random.Random(12)
        for _ in range(100):
            clusters = [tuple(source.uniform(-60, 60) for _ in range(3)) for _ in range(12)]
            candidates = quantizer.build_cluster_candidates(clusters)
            for _ in range(20):
                point, previous = tuple(source.uniform(-60, 60) for _ in range(3)), source.randrange(12)
                self.assertEqual(quantizer.nearest_cluster(point, previous, clusters, candidates),
                                 exhaustive_nearest(point, previous, clusters))

    def test_equal_rounded_colors_keep_both_populations(self):
        self.assertEqual(quantizer.cluster_populations([(0, 0, 0), (100, 0, 0), (0.0001, 0, 0), (50, 0, 0)], [3, 2, 4, 0]),
                         {0xff000000: 7, 0xffffffff: 2})

    def test_palettes_match_reference_and_keep_every_pixel(self):
        for seed, colors, count in ((1, 40, 6), (2, 200, 16), (3, 300, 32), (4, 12, 32)):
            with self.subTest(seed=seed):
                pixels = palette(seed, colors, colors * 5)
                starting = starts(pixels, count)
                actual = quantizer.quantize_wsmeans(pixels, count, [0xff000000 | r << 16 | g << 8 | b for r, g, b in starting])
                self.assertEqual(actual, reference(pixels, starting, count))
                self.assertEqual(sum(actual.values()), len(pixels))

    def test_empty_single_and_extra_starting_clusters(self):
        self.assertEqual(quantizer.quantize_wsmeans([], 8, []), {})
        self.assertEqual(quantizer.quantize_wsmeans([(255, 0, 0)] * 5, 8, [0xffff0000, 0xff00ff00]), {0xffff0000: 5})

    def test_source_color_is_scored_from_the_reference_palette(self):
        for seed in (5, 6):
            pixels = palette(seed, 180, 900)
            starting = [((argb >> 16) & 255, (argb >> 8) & 255, argb & 255) for argb in quantizer.quantize_wu(pixels, 128)]
            expected = reference(pixels, starting, 128)
            actual = quantizer.extract_source_color(pixels)
            with patch.object(quantizer, 'quantize_wsmeans', return_value=expected):
                self.assertEqual(actual, quantizer.extract_source_color(pixels))


if __name__ == '__main__':
    unittest.main(verbosity=2)
