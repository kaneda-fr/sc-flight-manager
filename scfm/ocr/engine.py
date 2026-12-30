"""Text finding and reading with the two PP-OCRv6 small models, using only onnxruntime, numpy and Pillow.

The models are PaddlePaddle's (Apache-2.0). The picture preparation, its parameters (sizes, thresholds, unclip
ratio, batch size, CTC decoding) follow RapidOCR (Apache-2.0); the code is our own. The models expect BGR.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime
from PIL import Image

DET_MODEL = "PP-OCRv6_det_small.onnx"
REC_MODEL = "PP-OCRv6_rec_small.onnx"

MAX_SIDE, MIN_SIDE = 2000, 30          # the picture as a whole
WIDE, PAD_HEIGHT = 8, 30               # a very flat picture is padded above and below before detection
DET_SHORT_SIDE = 736                   # smaller pictures are enlarged to this
THRESHOLD, BOX_SCORE, UNCLIP = 0.3, 0.5, 1.6
MIN_BOX, MAX_BOXES = 3, 1000
REC_HEIGHT, REC_WIDTH, REC_BATCH = 48, 320, 6
TEXT_SCORE = 0.5


@dataclass(frozen=True)
class Text:
    """A piece of text and its corners (top left, top right, bottom right, bottom left) in the picture."""

    text: str
    score: float
    box: np.ndarray

    @property
    def x0(self) -> float:
        return float(self.box[:, 0].min())

    @property
    def x1(self) -> float:
        return float(self.box[:, 0].max())

    @property
    def y(self) -> float:
        return float(self.box[:, 1].mean())

    @property
    def h(self) -> float:
        """The height of the line, whatever its tilt."""
        tl, tr, br, bl = self.box
        return float((np.linalg.norm(bl - tl) + np.linalg.norm(br - tr)) / 2)


def components(mask: np.ndarray) -> list[np.ndarray]:
    """The 8-connected regions of a boolean map, each as the (x, y) ends of its horizontal runs."""
    height, width = mask.shape
    padded = np.zeros((height, width + 2), np.int8)
    padded[:, 1:-1] = mask
    edges = np.diff(padded, axis=1)
    rows, starts = np.nonzero(edges == 1)
    _, ends = np.nonzero(edges == -1)  # exclusive; same order as the starts
    if not len(rows):
        return []
    # Runs of the row above that touch run i (also by a corner) form one block lo[i]:hi[i].
    stride = width + 2
    above = (rows - 1) * stride
    lo = np.searchsorted(rows * stride + ends, above + starts, "left")
    hi = np.searchsorted(rows * stride + starts, above + ends, "right")
    counts = np.maximum(hi - lo, 0)
    a = np.repeat(np.arange(len(rows)), counts)
    b = np.arange(counts.sum()) - np.repeat(np.cumsum(counts) - counts, counts) + np.repeat(lo, counts)

    label = np.arange(len(rows))
    while True:
        low = np.minimum(label[a], label[b])
        new = label.copy()
        np.minimum.at(new, label[a], low)
        np.minimum.at(new, label[b], low)
        while True:
            jumped = new[new]
            if np.array_equal(jumped, new):
                break
            new = jumped
        if np.array_equal(new, label):
            break
        label = new

    order = np.argsort(label, kind="stable")
    cuts = np.flatnonzero(np.diff(label[order])) + 1
    points = np.stack([np.stack([starts, rows], 1), np.stack([ends - 1, rows], 1)], 1)[order]
    return [group.reshape(-1, 2) for group in np.split(points, cuts)]


def _hull(points: np.ndarray) -> np.ndarray:
    """Convex hull (monotone chain)."""
    pts = sorted(set(map(tuple, points.tolist())))
    if len(pts) <= 2:
        return np.array(pts, float)

    def half(seq):
        out = []
        for x, y in seq:
            while len(out) > 1:
                (ax, ay), (bx, by) = out[-2], out[-1]
                if (bx - ax) * (y - ay) - (by - ay) * (x - ax) > 0:
                    break
                out.pop()
            out.append((x, y))
        return out[:-1]

    return np.array(half(pts) + half(reversed(pts)), float)


def min_rect(points: np.ndarray) -> tuple[np.ndarray, np.ndarray, float, float]:
    """The smallest rectangle around points: centre, unit vector along its long side, that length, the other."""
    hull = _hull(points)
    edges = np.roll(hull, -1, 0) - hull
    lengths = np.hypot(edges[:, 0], edges[:, 1])
    if not lengths.any():
        return hull[0], np.array([1.0, 0.0]), 0.0, 0.0
    u = edges[lengths > 0] / lengths[lengths > 0, None]  # a side of the rectangle lies on a side of the hull
    v = np.stack([-u[:, 1], u[:, 0]], 1)
    s, t = hull @ u.T, hull @ v.T
    widths, heights = s.max(0) - s.min(0), t.max(0) - t.min(0)
    i = int(np.argmin(widths * heights))
    center = u[i] * (s[:, i].max() + s[:, i].min()) / 2 + v[i] * (t[:, i].max() + t[:, i].min()) / 2
    if widths[i] >= heights[i]:
        return center, u[i], float(widths[i]), float(heights[i])
    return center, v[i], float(heights[i]), float(widths[i])


def _corners(center, axis, width, height) -> np.ndarray:
    a, b = axis * width / 2, np.array([-axis[1], axis[0]]) * height / 2
    return _clockwise(np.array([center - a - b, center + a - b, center + a + b, center - a + b]))


def _clockwise(points: np.ndarray) -> np.ndarray:
    """Corners as top left, top right, bottom right, bottom left."""
    by_x = points[np.argsort(points[:, 0], kind="stable")]
    left, right = by_x[:2], by_x[2:]
    tl, bl = left[np.argsort(left[:, 1], kind="stable")]
    tr, br = right[np.argsort(right[:, 1], kind="stable")]
    return np.array([tl, tr, br, bl])


def _score(prob: np.ndarray, center, axis, width, height) -> float:
    """Mean probability inside a rectangle."""
    corners = _corners(center, axis, width, height)
    x0, y0 = np.maximum(np.floor(corners.min(0)).astype(int), 0)
    x1, y1 = np.minimum(np.ceil(corners.max(0)).astype(int), (prob.shape[1] - 1, prob.shape[0] - 1))
    dx = np.arange(x0, x1 + 1) - center[0]
    dy = (np.arange(y0, y1 + 1) - center[1])[:, None]
    inside = (np.abs(dx * axis[0] + dy * axis[1]) <= width / 2 + 0.5) & (
        np.abs(dy * axis[0] - dx * axis[1]) <= height / 2 + 0.5)
    return float(prob[y0:y1 + 1, x0:x1 + 1][inside].mean()) if inside.any() else 0.0


def find_boxes(prob: np.ndarray, width: int, height: int) -> np.ndarray:
    """Text boxes (N x 4 x 2) in a picture of width x height, from the detector's probability map."""
    mask = prob > THRESHOLD
    grown = mask.copy()  # dilation by 2 x 2
    grown[1:] |= mask[:-1]
    grown[:, 1:] |= grown[:, :-1].copy()
    scale = np.array([width / prob.shape[1], height / prob.shape[0]])
    boxes = []
    for points in components(grown)[:MAX_BOXES]:
        if (np.ptp(points, axis=0) < MIN_BOX).any():
            continue
        center, axis, long, short = min_rect(points)
        if short < MIN_BOX or _score(prob, center, axis, long, short) < BOX_SCORE:
            continue
        grow = long * short * UNCLIP / (2 * (long + short))
        if short + 2 * grow < MIN_BOX + 2:
            continue
        box = np.round(_corners(center, axis, long + 2 * grow, short + 2 * grow) * scale)
        box = np.floor(np.clip(box, 0, (width - 1, height - 1)))
        if np.linalg.norm(box[0] - box[1]) < 4 or np.linalg.norm(box[0] - box[3]) < 4:
            continue
        boxes.append(box)
    return np.array(boxes).reshape(-1, 4, 2)


def crop(picture: np.ndarray, box: np.ndarray) -> np.ndarray:
    """The piece of the picture inside box, straightened. A tall piece is turned to lie flat."""
    tl, tr, br, bl = box
    width = max(int(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl))), 1)
    height = max(int(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr))), 1)
    quad = [float(v) for point in (tl, bl, br, tr) for v in point]
    piece = np.asarray(Image.fromarray(picture).transform(
        (width, height), Image.Transform.QUAD, quad, Image.Resampling.BICUBIC))
    return np.rot90(piece) if height / width >= 1.5 else piece


def decode(probs: np.ndarray, chars: list[str]) -> tuple[str, float]:
    """CTC: the best class of each step, repeats merged, blank (class 0) dropped."""
    best = probs.argmax(1)
    keep = best != 0
    keep[1:] &= best[1:] != best[:-1]
    if not keep.any():
        return "", 0.0
    return "".join(chars[i] for i in best[keep]), float(probs.max(1)[keep].mean())


def _resize(picture: np.ndarray, width: int, height: int) -> np.ndarray:
    if picture.shape[:2] == (height, width):
        return picture
    return np.asarray(Image.fromarray(picture).resize((width, height), Image.Resampling.BILINEAR))


def _tensor(picture: np.ndarray) -> np.ndarray:
    """RGB pixels as the models take them: BGR, channels first, -1 to 1."""
    return picture[:, :, ::-1].transpose(2, 0, 1).astype(np.float32) / 127.5 - 1


class Engine:
    def __init__(self, folder: Path, threads: int = 2) -> None:
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False  # give the memory back between pictures
        options.enable_mem_pattern = False   # pictures differ in shape; kept patterns add 250 MB
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")  # the game needs the CPU
        self._det, self._rec = (
            onnxruntime.InferenceSession(str(Path(folder) / name), options, providers=["CPUExecutionProvider"])
            for name in (DET_MODEL, REC_MODEL))
        characters = self._rec.get_modelmeta().custom_metadata_map["character"]
        self._chars = ["", *characters.removesuffix("\n").split("\n"), " "]

    def read(self, picture: np.ndarray) -> list[Text]:
        """Every text found in an RGB picture."""
        height, width = picture.shape[:2]
        if max(height, width) > MAX_SIDE or min(height, width) < MIN_SIDE:
            ratio = MAX_SIDE / max(height, width) if max(height, width) > MAX_SIDE else MIN_SIDE / min(height, width)
            picture = _resize(picture, *(max(round(int(n * ratio) / 32) * 32, 32) for n in (width, height)))
        back = np.array([width / picture.shape[1], height / picture.shape[0]])
        boxes = self._detect(picture)
        lines = self._recognise([crop(picture, box) for box in boxes])
        return [Text(text, score, box * back)
                for box, (text, score) in zip(boxes, lines) if text.strip() and score >= TEXT_SCORE]

    def line(self, picture: np.ndarray) -> str:
        """Read a picture that holds one line of text."""
        return self._recognise([picture])[0][0]

    def _detect(self, picture: np.ndarray) -> np.ndarray:
        height, width = picture.shape[:2]
        pad = 0
        if height <= PAD_HEIGHT or width / height > WIDE:
            pad = abs(max(int(width / WIDE), PAD_HEIGHT) * 2 - height) // 2
            picture = np.pad(picture, ((pad, pad), (0, 0), (0, 0)))
        tall = picture.shape[0]
        ratio = max(DET_SHORT_SIDE / min(tall, width), 1.0)
        size = [max(round(int(n * ratio) / 32) * 32, 32) for n in (width, tall)]
        tensor = _tensor(_resize(picture, *size))[None]
        prob = self._det.run(None, {self._det.get_inputs()[0].name: tensor})[0][0, 0]
        boxes = find_boxes(prob, width, tall)
        boxes[:, :, 1] = np.clip(boxes[:, :, 1] - pad, 0, height - 1)
        return boxes

    def _recognise(self, pieces: list[np.ndarray]) -> list[tuple[str, float]]:
        """(text, score) of each piece, read in batches of similar widths."""
        ratios = [piece.shape[1] / piece.shape[0] for piece in pieces]
        order = sorted(range(len(pieces)), key=ratios.__getitem__)
        out = [("", 0.0)] * len(pieces)
        name = self._rec.get_inputs()[0].name
        for start in range(0, len(order), REC_BATCH):
            group = order[start:start + REC_BATCH]
            width = int(REC_HEIGHT * max(REC_WIDTH / REC_HEIGHT, *(ratios[i] for i in group)))
            batch = np.zeros((len(group), 3, REC_HEIGHT, width), np.float32)
            for row, i in enumerate(group):
                used = max(min(int(np.ceil(REC_HEIGHT * ratios[i])), width), 1)
                batch[row, :, :, :used] = _tensor(_resize(pieces[i], used, REC_HEIGHT))
            for i, probs in zip(group, self._rec.run(None, {name: batch})[0]):
                out[i] = decode(probs, self._chars)
        return out
