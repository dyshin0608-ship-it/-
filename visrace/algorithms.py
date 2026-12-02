"""Instrumented sorting algorithms.

Each algorithm is a generator that mutates a list in place and yields events
describing every comparison and every write.  The event stream is what the
renderer draws and what the synthesiser turns into sound, so the audio and the
video are generated from the same ground truth: there is no stock footage and
no stock music anywhere in the pipeline.

Event shapes
------------
("cmp", i, j)    read-compare of positions i and j
("swap", i, j)   positions i and j exchanged
("set", i, v)    position i overwritten with value v
"""

from __future__ import annotations

from typing import Callable, Iterator, List, Tuple

Event = Tuple

# --------------------------------------------------------------------------
# algorithms
# --------------------------------------------------------------------------


def bubble_sort(a: List[int]) -> Iterator[Event]:
    n = len(a)
    for end in range(n - 1, 0, -1):
        swapped = False
        for i in range(end):
            yield ("cmp", i, i + 1)
            if a[i] > a[i + 1]:
                a[i], a[i + 1] = a[i + 1], a[i]
                yield ("swap", i, i + 1)
                swapped = True
        if not swapped:
            return


def insertion_sort(a: List[int]) -> Iterator[Event]:
    for i in range(1, len(a)):
        key = a[i]
        j = i - 1
        while j >= 0:
            yield ("cmp", j, i)
            if a[j] <= key:
                break
            a[j + 1] = a[j]
            yield ("set", j + 1, a[j])
            j -= 1
        a[j + 1] = key
        yield ("set", j + 1, key)


def selection_sort(a: List[int]) -> Iterator[Event]:
    n = len(a)
    for i in range(n - 1):
        lo = i
        for j in range(i + 1, n):
            yield ("cmp", lo, j)
            if a[j] < a[lo]:
                lo = j
        if lo != i:
            a[i], a[lo] = a[lo], a[i]
            yield ("swap", i, lo)


def shell_sort(a: List[int]) -> Iterator[Event]:
    n = len(a)
    gap = 1
    while gap * 3 + 1 < n:          # Knuth sequence
        gap = gap * 3 + 1
    while gap >= 1:
        for i in range(gap, n):
            key = a[i]
            j = i - gap
            while j >= 0:
                yield ("cmp", j, i)
                if a[j] <= key:
                    break
                a[j + gap] = a[j]
                yield ("set", j + gap, a[j])
                j -= gap
            a[j + gap] = key
            yield ("set", j + gap, key)
        gap //= 3


def quick_sort(a: List[int]) -> Iterator[Event]:
    stack = [(0, len(a) - 1)]
    while stack:
        lo, hi = stack.pop()
        if lo >= hi:
            continue
        pivot = a[hi]
        i = lo
        for j in range(lo, hi):
            yield ("cmp", j, hi)
            if a[j] < pivot:
                if i != j:
                    a[i], a[j] = a[j], a[i]
                    yield ("swap", i, j)
                i += 1
        if i != hi:
            a[i], a[hi] = a[hi], a[i]
            yield ("swap", i, hi)
        stack.append((lo, i - 1))
        stack.append((i + 1, hi))


def merge_sort(a: List[int]) -> Iterator[Event]:
    n = len(a)
    width = 1
    buf = list(a)
    while width < n:
        for lo in range(0, n, width * 2):
            mid = min(lo + width, n)
            hi = min(lo + width * 2, n)
            if mid >= hi:
                continue
            i, j, k = lo, mid, lo
            while i < mid and j < hi:
                yield ("cmp", i, j)
                if a[i] <= a[j]:
                    buf[k] = a[i]
                    i += 1
                else:
                    buf[k] = a[j]
                    j += 1
                k += 1
            while i < mid:
                buf[k] = a[i]
                i += 1
                k += 1
            while j < hi:
                buf[k] = a[j]
                j += 1
                k += 1
            for p in range(lo, hi):
                a[p] = buf[p]
                yield ("set", p, a[p])
        width *= 2


def heap_sort(a: List[int]) -> Iterator[Event]:
    n = len(a)

    def sift(root: int, end: int) -> Iterator[Event]:
        while True:
            child = root * 2 + 1
            if child >= end:
                return
            if child + 1 < end:
                yield ("cmp", child, child + 1)
                if a[child + 1] > a[child]:
                    child += 1
            yield ("cmp", root, child)
            if a[root] >= a[child]:
                return
            a[root], a[child] = a[child], a[root]
            yield ("swap", root, child)
            root = child

    for start in range(n // 2 - 1, -1, -1):
        yield from sift(start, n)
    for end in range(n - 1, 0, -1):
        a[0], a[end] = a[end], a[0]
        yield ("swap", 0, end)
        yield from sift(0, end)


def cocktail_sort(a: List[int]) -> Iterator[Event]:
    lo, hi = 0, len(a) - 1
    while lo < hi:
        swapped = False
        for i in range(lo, hi):
            yield ("cmp", i, i + 1)
            if a[i] > a[i + 1]:
                a[i], a[i + 1] = a[i + 1], a[i]
                yield ("swap", i, i + 1)
                swapped = True
        hi -= 1
        for i in range(hi, lo, -1):
            yield ("cmp", i - 1, i)
            if a[i - 1] > a[i]:
                a[i - 1], a[i] = a[i], a[i - 1]
                yield ("swap", i - 1, i)
                swapped = True
        lo += 1
        if not swapped:
            return


def gnome_sort(a: List[int]) -> Iterator[Event]:
    i = 1
    n = len(a)
    while i < n:
        if i == 0:
            i = 1
            continue
        yield ("cmp", i - 1, i)
        if a[i - 1] <= a[i]:
            i += 1
        else:
            a[i - 1], a[i] = a[i], a[i - 1]
            yield ("swap", i - 1, i)
            i -= 1


# --------------------------------------------------------------------------
# registry
# --------------------------------------------------------------------------

#: name -> (display label, generator, big-O label)
ALGORITHMS: dict[str, Tuple[str, Callable[[List[int]], Iterator[Event]], str]] = {
    "bubble": ("Bubble Sort", bubble_sort, "O(n^2)"),
    "insertion": ("Insertion Sort", insertion_sort, "O(n^2)"),
    "selection": ("Selection Sort", selection_sort, "O(n^2)"),
    "cocktail": ("Cocktail Shaker", cocktail_sort, "O(n^2)"),
    "gnome": ("Gnome Sort", gnome_sort, "O(n^2)"),
    "shell": ("Shell Sort", shell_sort, "O(n^1.3)"),
    "quick": ("Quick Sort", quick_sort, "O(n log n)"),
    "merge": ("Merge Sort", merge_sort, "O(n log n)"),
    "heap": ("Heap Sort", heap_sort, "O(n log n)"),
}


#: Korean names, for the Korean build of the video. Kept beside the registry
#: rather than inside it so the English tuple shape stays as callers expect.
LABELS_KO = {
    "bubble": "버블 정렬",
    "insertion": "삽입 정렬",
    "selection": "선택 정렬",
    "cocktail": "칵테일 정렬",
    "gnome": "그놈 정렬",
    "shell": "셸 정렬",
    "quick": "퀵 정렬",
    "merge": "병합 정렬",
    "heap": "힙 정렬",
}


def label_for(key: str, lang: str = "en") -> str:
    return LABELS_KO[key] if lang == "ko" else ALGORITHMS[key][0]


class Trace:
    """Replayable recording of one algorithm run."""

    __slots__ = ("key", "label", "complexity", "frames", "comparisons", "writes",
                 "initial", "final")

    def __init__(self, key: str, data: List[int]):
        label, fn, complexity = ALGORITHMS[key]
        self.key = key
        self.label = label
        self.complexity = complexity
        self.initial = list(data)

        work = list(data)
        # states[s] is the array after s events; stored as (index, value) deltas
        self.frames: List[Tuple[Event, Tuple[int, ...]]] = []
        comparisons = writes = 0
        for ev in fn(work):
            kind = ev[0]
            if kind == "cmp":
                comparisons += 1
                touched = (ev[1], ev[2])
            elif kind == "swap":
                writes += 2
                touched = (ev[1], ev[2])
            else:
                writes += 1
                touched = (ev[1],)
            self.frames.append((ev, touched))
        self.comparisons = comparisons
        self.writes = writes
        self.final = work

    def __len__(self) -> int:
        return len(self.frames)


def replay(trace: Trace) -> Iterator[List[int]]:
    """Yield the array state after each event of a trace."""
    a = list(trace.initial)
    yield list(a)
    for ev, _ in trace.frames:
        if ev[0] == "swap":
            i, j = ev[1], ev[2]
            a[i], a[j] = a[j], a[i]
        elif ev[0] == "set":
            a[ev[1]] = ev[2]
        yield list(a)
